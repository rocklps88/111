#!/usr/bin/env python3
import io, json, re, urllib.request, zipfile
from pathlib import Path
from capstone import Cs, CS_ARCH_X86, CS_MODE_64

ZIP_URL = "https://raw.githubusercontent.com/rocklps88/111/main/iMorph-1.5.340(menu)%5BChina%201.60.1.71309%5D.zip"
TRANSLATIONS = "iMorph-1.5.340-China-ui-strings-zh-CN.json"

def pe_sections(buf):
    pe=int.from_bytes(buf[0x3c:0x40],"little")
    n=int.from_bytes(buf[pe+6:pe+8],"little")
    optsz=int.from_bytes(buf[pe+20:pe+22],"little")
    opt=pe+24
    sec_off=opt+optsz
    out=[]
    for i in range(n):
        p=sec_off+i*40
        name=buf[p:p+8].split(b"\0",1)[0].decode("ascii","replace")
        vs,va,rs,rp=__import__("struct").unpack_from("<IIII",buf,p+8)
        out.append({"name":name,"virtual_size":vs,"rva":va,"raw_size":rs,"raw_offset":rp})
    return out

def main():
    req=urllib.request.Request(ZIP_URL,headers={"User-Agent":"iMorph-zhcn-xref-generator"})
    with urllib.request.urlopen(req,timeout=60) as r: raw=r.read()
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        dll_name=next(n for n in z.namelist() if n.lower().endswith("imorph.dll"))
        dll=z.read(dll_name)
    translations=json.loads(Path(TRANSLATIONS).read_text(encoding="utf-8"))["translations"]
    secs=pe_sections(dll)
    text=next(s for s in secs if s["name"]==".text")
    rdata=next(s for s in secs if s["name"]==".rdata")
    md=Cs(CS_ARCH_X86,CS_MODE_64); md.skipdata=True
    entries={}
    for ins in md.disasm(dll[text["raw_offset"]:text["raw_offset"]+text["raw_size"]],text["rva"]):
        if ins.mnemonic!="lea": continue
        m=re.search(r"\[rip\s*([+-])\s*(0x[0-9a-fA-F]+)\]",ins.op_str)
        if not m: continue
        disp=int(m.group(2),16)*(1 if m.group(1)=="+" else -1)
        target=ins.address+ins.size+disp
        if not (rdata["rva"]<=target<rdata["rva"]+rdata["raw_size"]): continue
        target_off=rdata["raw_offset"]+target-rdata["rva"]
        if not (0xAB3F0<=target_off<=0xAC500): continue
        end=dll.find(b"\0",target_off,min(len(dll),target_off+2048))
        if end<0: continue
        try: original=dll[target_off:end].decode("ascii")
        except UnicodeDecodeError: continue
        if original not in translations: continue
        ins_off=text["raw_offset"]+ins.address-text["rva"]
        if ins.size!=7 or dll[ins_off+1]!=0x8D: continue
        ref={"instruction_file_offset":ins_off,"displacement_file_offset":ins_off+3,"target_file_offset":target_off,"target_rva":target,"opcode":"LEA"}
        entries.setdefault(original,[]).append(ref)
    doc={
      "target":"WoW Forever 1.60.1.71309 / iMorph 1.5.340 China",
      "source":"iMorph.dll extracted from the China ZIP in the user's repository",
      "method":"Capstone x86-64 disassembly with skip-data; only decoded seven-byte RIP-relative LEA instructions targeting exact ASCII strings in the China UI string block are included.",
      "verified_with_disassembler":True,
      "summary":{"unique_strings_with_references":len(entries),"verified_LEA_references":sum(len(v) for v in entries.values()),"scanned_string_block_file_offsets":"0xAB3F0–0xAC500"},
      "entries":[{"string":s,"references":refs} for s,refs in sorted(entries.items())]
    }
    Path("iMorph-1.5.340-China-ui-string-xrefs.json").write_text(json.dumps(doc,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps(doc["summary"],ensure_ascii=False,indent=2))
if __name__=="__main__": main()
