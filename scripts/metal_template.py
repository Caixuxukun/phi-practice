"""Build a Metal blit shader bundle skeleton from the target player's serialization ABI."""
import sys, struct, zipfile, pathlib
ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'tools/python'))
import UnityPy
import lz4.block
from copy import deepcopy

SLOT = 384 * 1024  # Keep in sync with METAL_SOURCE_SLOT in metal_material.h.
MARK = b'PRACTICE_MSL_SOURCE'
CAB = 'CAB-ed17e000000000000000000000000001'

def make(ipa):
 with zipfile.ZipFile(ipa) as z:
  base = 'Payload/Phigros.app/Data/'
  scene = UnityPy.load(z.read(base+'sharedassets12.assets'))
  package = UnityPy.load(z.read(base+'Raw/aa/iOS/681240763853f5d1bcec164f2b79a001.bundle'))
 reader = next(o for o in scene.objects if o.type.name=='Shader' and o.read().m_ParsedForm.m_Name=='Unlit/SubtractBlockBlender')
 d = reader.read_typetree()
 form = d['m_ParsedForm']
 form['m_Name'] = 'Hidden/PracticeMetal'
 p = form['m_SubShaders'][0]['m_Passes'][0]
 cb = p['progFragment']['m_CommonParameters']['m_ConstantBuffers'][0]
 p['m_NameIndices'].append(('_PracticeParams',max(i for _,i in p['m_NameIndices'])+1))
 cb['m_VectorParams']=[dict(m_NameIndex=p['m_NameIndices'][-1][1],m_Index=0,m_ArraySize=129,m_Type=0,m_Dim=4)]
 cb['m_Size']=129*16
 for j in range(2):
  name='_PracticeAux'+str(j);idx=max(i for _,i in p['m_NameIndices'])+1
  prop=deepcopy(next(a for a in form['m_PropInfo']['m_Props'] if a['m_Name']=='_MainTex'))
  prop['m_Name']=name;form['m_PropInfo']['m_Props'].append(prop)
  tex=deepcopy(p['progFragment']['m_CommonParameters']['m_TextureParams'][0])
  tex.update(m_NameIndex=idx,m_Index=j+1,m_SamplerIndex=j+1)
  p['m_NameIndices'].append((name,idx));p['progFragment']['m_CommonParameters']['m_TextureParams'].append(tex)
 # Both the player parameter block and the parsed pass describe the same buffer.
 raw=lz4.block.decompress(bytes(d['compressedBlob']),uncompressed_size=d['decompressedLengths'][0][0])
 chunks=[]
 count=struct.unpack_from('<I',raw)[0]
 for i in range(count):
  a,n,_=struct.unpack_from('<3I',raw,4+i*12)
  block=bytearray(raw[a:a+n])
  if i==2:
   assert block[28:36]==b'FGlobals'
   struct.pack_into('<I',block,36,cb['m_Size'])
  if i in (3,4):
   # The mask pass writes only R/RG. Its Metal program header also declares
   # that component mask; fullscreen color effects need all four channels.
   assert block[72] in (0xf1,0xf3)
   block[72]=0xff
   start=block.index(b'#include')
   end=32+struct.unpack_from('<I',block,28)[0]
   tail=block[(end+3)&~3:]
   block=block[:start]+MARK.ljust(SLOT,b' ')+b'\n\0'
   size=len(block)-32
   while len(block)%4:block.append(0)
   block.extend(tail)
   struct.pack_into('<I',block,28,size)
  chunks.append(block)
 off=4+12*count
 hdr=bytearray(struct.pack('<I',count))
 for b in chunks:
  hdr+=struct.pack('<III',off,len(b),0);off+=len(b)
 raw=hdr+b''.join(chunks)
 # Literal-only LZ4 keeps the fixed-size source slots editable in memory.
 remain=len(raw)-15
 blob=b'\xf0'+b'\xff'*(remain//255)+bytes([remain%255])+raw
 d['compressedBlob']=blob;d['compressedLengths']=[[len(blob)]];d['decompressedLengths']=[[len(raw)]]
 reader.save_typetree(d)
 bundle=next(iter(package.files.values()))
 sf=next(o.assets_file for o in package.objects)
 ab=next(o for o in sf.objects.values() if o.type.name=='AssetBundle')
 dummy=next(o for o in sf.objects.values() if o.type.name=='TextAsset')
 meta=ab.read_typetree(); info=meta['m_Container'][0][1]
 meta['m_Container']=[('practice.shader',info)]
 meta['m_Name']=meta['m_AssetBundleName']='practice-metal'
 ab.save_typetree(meta)
 sf._enable_type_tree=False
 sf.types[dummy.type_id]=reader.serialized_type
 reader.path_id=dummy.path_id;reader.type_id=dummy.type_id;reader.assets_file=sf
 sf.objects[dummy.path_id]=reader
 bundle.files={CAB:sf}
 data=bundle.save(packer='none')
 assert data.count(MARK)==2 and CAB.encode() in data
 check=UnityPy.load(data)
 shader=next(o.read() for o in check.objects if o.type.name=='Shader')
 test=lz4.block.decompress(bytes(shader.compressedBlob),uncompressed_size=len(raw))
 assert test==raw
 return data

if __name__=='__main__':
 data=make(next((ROOT/'dist').glob('*4.0.5-decrypted.ipa')))
 (ROOT/'dist/practice-metal.template').write_bytes(data)
 print('Metal blit template',len(data))
