"""Version-locked, offline ARM64 hooks. Original IPA is never modified."""
from __future__ import annotations
import argparse, hashlib, json, pathlib, struct, zipfile, plistlib
ROOT=pathlib.Path(__file__).resolve().parents[1]
FRAMEWORK='Payload/Phigros.app/Frameworks/UnityFramework.framework/UnityFramework'
LIBRARY='Payload/Phigros.app/Frameworks/PhigrosPractice.dylib'
LOAD_PATH=b'@loader_path/../PhigrosPractice.dylib\0'
HOOK_NAMES={'SongSelector$$Update':0,'ProgressControl$$Update':1,'Pause$$Update':2,'Chapter8SelectMusicControl$$Update':3,'AddressableAudioSource$$Update':4}
def u32(b,p):return struct.unpack_from('<I',b,p)[0]
def commands(b):
    assert u32(b,0)==0xfeedfacf and u32(b,4)==0x100000c,'Expected thin ARM64 Mach-O'
    p=32
    for _ in range(u32(b,16)):
        cmd,size=struct.unpack_from('<II',b,p);yield p,cmd,size;p+=size

def branch(pc,target,link=False):
    delta=target-pc
    assert delta%4==0 and -(1<<27)<=delta<(1<<27)
    return (0x94000000 if link else 0x14000000)|((delta>>2)&0x3ffffff)

def adr(pc,target,reg):
    d=target-pc;assert -(1<<20)<=d<(1<<20)
    return 0x10000000|((d&3)<<29)|(((d>>2)&0x7ffff)<<5)|reg

def trampoline(base,original,first,dlsym,kind):
    # All hooks are void instance Update() methods: x0=self, x1=MethodInfo.
    # Preserve original arguments and frame/LR; dispatch returns 1 to replace Update.
    w=[0xa9be7bfd,0xa90107e0,0x910003fd,0x92800020,0,0,0,0xaa0003f0,
       0xa94107e0,0x52800002|(kind<<5),0xd63f0200,0,0xa8c27bfd,0xd65f03c0,
       0xa94107e0,0xa8c27bfd,first,0]
    fallback=base+14*4
    w[4]=adr(base+16,base+len(w)*4,1)
    w[5]=branch(base+20,dlsym,True)
    w[6]=0xb4000000|(((fallback-(base+24))//4)<<5)
    w[11]=0x34000000|(((fallback-(base+44))//4)<<5)
    w[17]=branch(base+68,original+4)
    return struct.pack('<'+'I'*len(w),*w)+b'PhiPracticeDispatch\0'

def custom_trampoline(base,original,first,dlsym,kind,epilogue=False):
    # Constructor: x0=self, x1=key, x2=MethodInfo. Release: x0=self.
    # Epilogue hook has live self in x20, before restoring the ctor frame.
    w=[0xa9bd7bfd,0xa90107e0,0xf90013e2,0x92800020,0,0,0,0xaa0003f0,
       0xa94107e0,0xf94013e2,0x52800003|(kind<<5),0xd63f0200,0,
       0xa8c37bfd,0xd65f03c0,0xa94107e0,0xf94013e2,0xa8c37bfd,first,0]
    if kind==11:
        w[2]=0xa9020fe2  # preserve the fourth IL2CPP argument for native fallback
        w[16]=0xa9420fe2
    fallback=base+15*4
    w[4]=adr(base+16,base+len(w)*4,1);w[5]=branch(base+20,dlsym,True)
    w[6]=0xb4000000|(((fallback-(base+24))//4)<<5)
    w[12]=branch(base+48,fallback) if epilogue else 0x34000000|(((fallback-(base+48))//4)<<5)
    if epilogue:w[8]=0xaa1303e0 if kind==9 else 0xaa1403e0 # mov x0,x20; other args unused
    w[19]=branch(base+76,original+4)
    return struct.pack('<'+'I'*len(w),*w)+b'PhiCustomDispatch\0'

def dlsym_stub(b):
    sy=dy=st=None
    for p,c,size in commands(b):
        if c==2:sy=struct.unpack_from('<4I',b,p+8)
        if c==0xb:dy=struct.unpack_from('<18I',b,p+8)
        if c==0x19:
            n=u32(b,p+64)
            for q in range(p+72,p+72+n*80,80):
                sec=struct.unpack_from('<16s16s2Q8I',b,q)
                if sec[0].rstrip(b'\0')==b'__stubs':st=sec
    assert sy and dy and st
    for i in range(st[3]//st[10]):
        ix=u32(b,dy[12]+4*(st[9]+i))
        if ix>=sy[1]:continue
        ix=u32(b,sy[0]+ix*16);end=b.index(0,sy[2]+ix)
        if b[sy[2]+ix:end]==b'_dlsym':return st[2]+i*st[10]
    raise ValueError('No dlsym stub')

def patch_binary(original,manifest):
    assert hashlib.sha256(original).hexdigest()==manifest['unity_sha256'],'Wrong game binary; refusing offsets'
    b=bytearray(original);stub=dlsym_stub(b)
    for p,c,size in commands(b):
        if c==0x2c:assert u32(b,p+16)==0,'Encrypted binary is not supported'
    n=u32(b,16);sz=u32(b,20);loadsize=(24+len(LOAD_PATH)+7)&~7
    assert 32+sz+loadsize<0x3000 and not any(b[32+sz:32+sz+loadsize])
    load=struct.pack('<6I',0xc,loadsize,24,0,0x10000,0x10000)+LOAD_PATH
    b[32+sz:32+sz+loadsize]=load.ljust(loadsize,b'\0')
    struct.pack_into('<II',b,16,n+1,sz+loadsize)
    for i,h in enumerate(manifest['hooks']):
        pc=h['address'];base=h.get("slot",0x3000+i*128);first=u32(b,pc)
        assert original[pc:pc+16].hex()==h['prologue']
        # Relocate a single SP-relative store/sub instruction; never PC-relative code.
        assert first&0xffc00000 in (0xa9800000,0x6d800000,0xd1000000) or (h.get('mode')=='epilogue' and first==0xa9477bfd),hex(first)
        code=(custom_trampoline(base,pc,first,stub,h['kind'],h.get('mode')=='epilogue') if h.get('custom') else trampoline(base,pc,first,stub,h['kind']));assert len(code)<=128
        assert not any(b[base:base+128]),'Code cave is not empty'
        b[base:base+len(code)]=code;struct.pack_into('<I',b,pc,branch(pc,base))
    if 'private_records' in manifest:
        from private_records import install
        install(b,manifest['private_records'],stub,branch,adr)
    for edit in manifest.get('patches',[]):
        address=edit['address'];old=bytes.fromhex(edit['original']);new=bytes.fromhex(edit['replacement'])
        assert len(old)==len(new) and original[address:address+len(old)]==old,edit['name']
        assert bytes(b[address:address+len(old)])==old,'Overlapping patch: '+edit['name']
        b[address:address+len(new)]=new
    return bytes(b)

def build(ipa,out,lib,manifest,diagnostics=False):
    assert ipa.resolve()!=out.resolve()
    with zipfile.ZipFile(ipa) as src:
        patched=patch_binary(src.read(FRAMEWORK),manifest)
        out.parent.mkdir(parents=True,exist_ok=True)
        # This IPA exceeds Python's conservative 2 GiB threshold but fits classic ZIP.
        # Fail cleanly if a future build actually requires ZIP64.
        old_limit=zipfile.ZIP64_LIMIT
        zipfile.ZIP64_LIMIT=0xffffffff
        try:
            _write_classic_ipa(src,out,patched,lib)
        finally:
            zipfile.ZIP64_LIMIT=old_limit
    print(out)

def _write_classic_ipa(src,out,patched,lib):
    with zipfile.ZipFile(out,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=1,allowZip64=False) as dst:
        for directory in ('Payload/', 'Payload/Phigros.app/'):
            if directory not in src.NameToInfo:
                dst.mkdir(directory)
        if plistlib.loads(src.read("Payload/Phigros.app/Info.plist"))["CFBundleShortVersionString"]=="4.0.5" and b"practice-metal.template" in lib.read_bytes():
            from metal_template import make
            dst.writestr("Payload/Phigros.app/Data/Raw/practice-metal.template",make(src.filename))
            tools=pathlib.Path(__file__).resolve().parents[1]/"tools"
            credits=(tools/"glslang/LICENSE.txt").read_bytes()+b"\nSPIRV-Cross\n"+(tools/"SPIRV-Cross/LICENSE").read_bytes()
            dst.writestr("Payload/Phigros.app/PracticeShaderLicenses.txt",credits)
        for item in src.infolist():
            # A modified app must be signed afresh, including both native binaries.
            if '/_CodeSignature/' in item.filename or '/SC_Info/' in item.filename or item.filename.endswith('embedded.mobileprovision'):continue
            if item.filename==FRAMEWORK:dst.writestr(item,patched);continue
            if item.filename=='Payload/Phigros.app/Info.plist':
                info=plistlib.loads(src.read(item));info['UIFileSharingEnabled']=True;info['LSSupportsOpeningDocumentsInPlace']=True
                dst.writestr(item,plistlib.dumps(info,fmt=plistlib.FMT_BINARY));continue
            with src.open(item) as reader,dst.open(item,'w') as writer:
                while chunk:=reader.read(4*1024*1024):writer.write(chunk)
        item=zipfile.ZipInfo(LIBRARY);item.external_attr=0o100755<<16;item.compress_type=zipfile.ZIP_DEFLATED
        dst.writestr(item,lib.read_bytes())

if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('--ipa',type=pathlib.Path,required=True);ap.add_argument('--out',type=pathlib.Path,required=True)
    ap.add_argument('--library',type=pathlib.Path,default=ROOT/'dist/PhigrosPractice.dylib')
    args=ap.parse_args()
    if args.out.exists():ap.error('Output already exists. Choose a new output filename.')
    if not __debug__:ap.error('Run Python without -O so binary validation remains enabled.')
    manifest=json.loads((ROOT/'analysis/patch-manifest-4.0.5.json').read_text())
    build(args.ipa,args.out,args.library,manifest)
