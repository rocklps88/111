#!/usr/bin/env python3
import hashlib, json, re, struct, urllib.request, zipfile, io
from pathlib import Path

SOURCES = {
 "old_1_5_353": "https://raw.githubusercontent.com/rocklps88/111/main/iMorph-1.5.353(menu)%5B1.60.1.71309%5D.zip",
 "china_1_5_340": "https://raw.githubusercontent.com/rocklps88/111/main/iMorph-1.5.340(menu)%5BChina%201.60.1.71309%5D.zip",
}
def get_dll(url):
    req=urllib.request.Request(url, headers={"User-Agent":"iMorph-compat-analysis"})
    with urllib.request.urlopen(req, timeout=60) as r: zbytes=r.read()
    with zipfile.ZipFile(io.BytesIO(zbytes)) as z:
        names=z.namelist()
        dll=[n for n in names if n.lower().endswith("imorph.dll")]
        if len(dll)!=1: raise RuntimeError(f"Expected one iMorph.dll, got {dll}")
        return zbytes, z.read(dll[0]), names

def pe_info(b):
    if b[:2]!=b"MZ": raise ValueError("not PE")
    pe=struct.unpack_from("<I",b,0x3c)[0]
    if b[pe:pe+4]!=b"PE\0\0": raise ValueError("bad PE signature")
    machine,nsec=struct.unpack_from("<HH",b,pe+4)
    optsz=struct.unpack_from("<H",b,pe+20)[0]; opt=pe+24
    magic=struct.unpack_from("<H",b,opt)[0]
    imagebase=struct.unpack_from("<Q",b,opt+24)[0] if magic==0x20b else struct.unpack_from("<I",b,opt+28)[0]
    sec_align,file_align=struct.unpack_from("<II",b,opt+32)
    size_image,size_headers=struct.unpack_from("<II",b,opt+56)
    sections=[]
    for i in range(nsec):
        p=opt+optsz+i*40
        name=b[p:p+8].split(b"\0",1)[0].decode("ascii","replace")
        vs,va,rs,rp=struct.unpack_from("<IIII",b,p+8)
        chars=struct.unpack_from("<I",b,p+36)[0]
        sections.append(dict(name=name,virtual_size=vs,rva=va,raw_size=rs,raw_offset=rp,characteristics=hex(chars)))
    return dict(pe_offset=pe,machine=hex(machine),sections_count=nsec,optional_magic=hex(magic),image_base=hex(imagebase),section_alignment=sec_align,file_alignment=file_align,size_of_image=size_image,size_of_headers=size_headers,sections=sections)

def strings(b):
    out=[]
    for m in re.finditer(rb"[\x20-\x7e]{5,}",b):
        s=m.group().decode("ascii","replace")
        if any(k in s.lower() for k in ("imgui","proggy","character","barbershop","appearances","morph","mount","housing","shape","title","items","spells","misc","aura")):
            out.append({"offset":hex(m.start()),"text":s[:240]})
    return out[:1000]

def occurrences(b,needle):
    found=[]; p=0
    while True:
        p=b.find(needle,p)
        if p<0: break
        found.append(hex(p)); p+=1
    return found

def main():
    blobs={}
    report={"source_urls":SOURCES,"files":{}}
    for key,url in SOURCES.items():
        z,dll,names=get_dll(url); blobs[key]=dll
        report["files"][key]={"zip_bytes":len(z),"zip_sha256":hashlib.sha256(z).hexdigest(),"dll_bytes":len(dll),"dll_sha256":hashlib.sha256(dll).hexdigest(),"dll_crc32":hex(__import__("zlib").crc32(dll)&0xffffffff),"members":names,"pe":pe_info(dll),"interesting_strings":strings(dll)}
    old=blobs["old_1_5_353"]; new=blobs["china_1_5_340"]
    n=min(len(old),len(new)); diffs=[i for i in range(n) if old[i]!=new[i]]
    ranges=[]
    for p in diffs:
        if not ranges or p>ranges[-1][1]+1: ranges.append([p,p])
        else: ranges[-1][1]=p
    ranges=[{"start":hex(a),"end":hex(b),"length":b-a+1,"old":old[a:min(b+1,a+32)].hex(),"new":new[a:min(b+1,a+32)].hex()} for a,b in ranges]
    report["binary_diff"]={"same_length":len(old)==len(new),"common_prefix_bytes":next((i for i,(a,b) in enumerate(zip(old,new)) if a!=b),n),"different_byte_count":len(diffs),"difference_ranges":ranges[:500],"old_tail_hex":old[n:].hex(),"new_tail_hex":new[n:].hex()}
    for key,dll in (("old",old),("china",new)):
        report[key+"_known_patch_sites"]={
          "font_lea_signature":occurrences(dll,bytes.fromhex("4c 8d 1d 37 ae 05 00")),
          "glyph_lea_signature":occurrences(dll,bytes.fromhex("4c 8d 35 a9 dd 05 00")),
          "font_size_ecx_signature":occurrences(dll,bytes.fromhex("b9 70 25 00 00")),
          "font_size_r8d_signature":occurrences(dll,bytes.fromhex("41 b8 70 25 00 00")),
          "ProggyClean":occurrences(dll,b"ProggyClean"),
          "imgui_dx12":occurrences(dll,b"imgui_impl_dx12"),
          "imgui_win32":occurrences(dll,b"imgui_impl_win32")}
    # Decode x64 instructions and recover RIP-relative references in each build.
    try:
        from capstone import Cs, CS_ARCH_X86, CS_MODE_64
        from capstone.x86 import X86_OP_MEM
        from capstone.x86_const import X86_REG_RIP
        report["disassembly"] = {}
        for key, dll in (("old", old), ("china", new)):
            pe=pe_info(dll); textsec=next(s for s in pe["sections"] if s["name"]==".text")
            rdata=next(s for s in pe["sections"] if s["name"]==".rdata")
            start=textsec["raw_offset"]; end=start+textsec["raw_size"]
            md=Cs(CS_ARCH_X86,CS_MODE_64); md.detail=True
            refs=[]; all_rip_leas=[]
            for ins in md.disasm(dll[start:end], textsec["rva"]):
                target=None
                for op in ins.operands:
                    if op.type==X86_OP_MEM and op.mem.base==X86_REG_RIP:
                        target=ins.address+ins.size+op.mem.disp
                        break
                if target is None: continue
                target_off=rdata["raw_offset"]+(target-rdata["rva"])
                if rdata["rva"] <= target < rdata["rva"]+rdata["raw_size"]:
                    line={"file_offset":hex(start+ins.address-textsec["rva"]),"rva":hex(ins.address),"mnemonic":ins.mnemonic,"op_str":ins.op_str,"target_rva":hex(target),"target_file_offset":hex(target_off)}
                    if ins.mnemonic=="lea" and target_off>=rdata["raw_offset"]+rdata["raw_size"]-0x8000:
                        all_rip_leas.append(line)
                    # Include UI labels, font marker, and likely nearby embedded font payload.
                    if any(s in dll[target_off:target_off+96] for s in (b"Character",b"Barbershop",b"Appearances",b"ItemSet Version",b"NPC Mount",b"Active Auras",b"ProggyClean")) or (0xA5000 <= target_off <= 0xA8000):
                        refs.append(line)
            report["disassembly"][key]={"selected_rip_references":refs[:1000],"rip_lea_near_font_region":all_rip_leas[:1000]}
    except Exception as e:
        report["disassembly_error"]=repr(e)
    Path("imorph-china-analysis.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps(report,ensure_ascii=False,indent=2))
if __name__=="__main__": main()
