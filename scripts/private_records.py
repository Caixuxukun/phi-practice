"""4.0.5 presentation-only unlock and separate result-record routing."""
import struct

def install(b, spec, stub, branch, adr):
    def emit(base, words, symbol=b''):
        code = struct.pack('<' + 'I'*len(words), *words) + symbol
        assert len(code) <= 128 and not any(b[base:base+len(code)])
        b[base:base+len(code)] = code
    def replace_call(pc, old, new):
        assert struct.unpack_from('<I',b,pc)[0] == branch(pc,old,True)
        struct.pack_into('<I',b,pc,branch(pc,new,True))

    # Original out parameters x2=unlockType, x3=bool[]*, x4=appeared.
    # Run the unmodified query first and only override the menu's returned values.
    pc=0x3ca0
    emit(pc,[0xa9bd7bfd,0xa9010fe2,0xf90013e4,branch(pc+12,spec['unlock'],True),
             0xa9410fe2,0xf94013e4,0x12800008,0xb9000048,0x52800028,0x39000088,
             0xf9400069,0xb40000e9,0xf9400d2a,0x91008129,0xb400008a,
             0x38001528,0xf100054a,0x54ffffc1,0xa8c37bfd,0xd65f03c0])
    for site in spec['menu_calls']:replace_call(site,spec['unlock'],pc)
    # Dispatcher returns a private record or a handled-write sentinel.
    # Native reads for statistics, cloud summaries and unlock queries never enter this veneer.
    for write,pc,target in [(False,0x3d00,spec['getter']),(True,0x3d80,spec['setter'])]:
        words=[0xa9bc7bfd,0xa90107e0,0xa9020fe2,0xf9001be4,0x92800020,0,0,
               0xaa0003f0,0xb4000130,0xa94107e0,0xa9420fe2,0x52800004|(int(write)<<5),
               0xd63f0200,0xb4000060,0xa8c47bfd,0xd65f03c0,
               0xa94107e0,0xa9420fe2,0xf9401be4,0xa8c47bfd]
        # Symbol lookup failure suppresses writes and delegates reads to the game.
        words[8]=0xb4000000|(((14 if write else 16)-8)<<5)|16
        words[5]=adr(pc+20,pc+(len(words)+(2 if write else 1))*4,1)
        words[6]=branch(pc+24,stub,True)
        if write:
            first=struct.unpack_from('<I',b,target)[0];assert first==0xa9bc5ff8
            words.append(first)
            struct.pack_into('<I',b,target,branch(target,pc))
        words.append(branch(pc+4*len(words),target+(4 if write else 0)))
        emit(pc,words,b'PhiLocalRecord\0')
        if not write:
            for site in spec['result_reads']:replace_call(site,target,pc)
    # All save methods are static void. Preserve the floating argument to
    # SaveFloat as well as integer/object arguments across dynamic dispatch.
    common=0x3e00
    words=[0xa9ba7bfd,0xa90107e0,0xa9020fe2,0xf9001bf1,0x3d8013e0,0x92800020,0,0,
           0xb40000a0,0xd63f0000,0x35000060,0x14000004,0xd503201f,0xa8c67bfd,0xd65f03c0,
           0xa94107e0,0xa9420fe2,0xf9401bf1,0x3dc013e0,0xa8c67bfd,0xd61f0220]
    words[6]=adr(common+24,common+len(words)*4,1);words[7]=branch(common+28,stub,True)
    emit(common,words,b'PhiBlockProgressWrite\0')
    for i,target in enumerate(spec['progress_writes']):
        pc=0x3e80+16*i
        first=struct.unpack_from('<I',b,target)[0]
        assert first&0xffc00000 in (0xa9800000,0xd1000000),hex(first)
        emit(pc,[adr(pc,pc+8,17),branch(pc+4,common),first,branch(pc+12,target+4)])
        struct.pack_into('<I',b,target,branch(target,pc))
    # Restrict the two native catalogue getters at the cloud/RKS call sites.
    # A missing export returns null and aborts serialization before upload.
    for i,(target,sites) in enumerate(spec['official_catalogues']):
        pc=0x2800+128*i
        words=[0xa9be7bfd,0xf9000be0,0x92800020,0,0,0xb4000080,0xaa0003f0,0xf9400be0,0,
               0xa8c27bfd,0xd65f03c0]
        words[3]=adr(pc+12,pc+len(words)*4,1)
        words[4]=branch(pc+16,stub,True)
        # Tail call with receiver and distinct export for each catalogue getter.
        words[8]=0xd63f0200
        emit(pc,words,[b'PhiOfficialCatalogue\0',b'PhiOfficialSummaryCatalogue\0'][i])
        for site in sites:replace_call(site,target,pc)

    # Keep the original AllSong catalogue query available to the save policy.
    # Only direct menu callers enter through the marker; its return address
    # is available in GetChapterWithCode's saved frame throughout the query.
    entry=0x2a00
    emit(entry,[0xa9bf7bfd,branch(entry+4,0x14a7560,True),0xa8c17bfd,0xd65f03c0])
    replace_call(0x155c2ec,0x14a7560,entry)
    tail=0x14a755c
    assert struct.unpack_from('<I',b,tail)[0]==branch(tail,0x14a7560)
    struct.pack_into('<I',b,tail,branch(tail,entry))
    for i,(site,real,menu) in enumerate([(0x14a77fc,0x14a296c,0x14a2538),
            (0x14a7b7c,spec['unlock'],0x3ca0),(0x14a7bc0,spec['unlock'],0x3ca0),
            (0x14a7c7c,0x14a7c48,0x14a7c80)]):
        pc=0x2a40+32*i
        # ldr x16,[fp,#8]; adr x17,marker; eor x16,x16,x17; cbz x16,menu
        words=[0xf94007b0,adr(pc+4,entry+8,17),0xca110210,0xb4000050,
               branch(pc+16,real),branch(pc+20,menu)]
        if i==3:
            # Native tbnz on original list membership, regardless of call ABI.
            words[3]=0xb4000070
            words[4:]=[0x37000040,branch(pc+20,menu),branch(pc+24,real)]
            words[3]=0xb4000050  # menu skips straight to the include branch
            assert struct.unpack_from('<I',b,site)[0]==0x3707fe60
            struct.pack_into('<I',b,site,branch(site,pc))
        else:replace_call(site,real,pc)
        emit(pc,words)
