"""End-to-end delivery protocol. Only a fresh rebuild from explicit input can attest a package."""
import json
import math
import os
import re
import tempfile
from contextlib import contextmanager
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

from dwelling_input import load, digest_file
from socket_budget import require, key_of


@contextmanager
def publish(target):
    """Reserve a fresh name among cooperating writers; never replace an earlier result."""
    target = Path(target).absolute()
    target.parent.mkdir(parents=True, exist_ok=True)
    flag = target.with_name("." + target.name + ".publishing")
    with flag.open("xb"):
        pass
    try:
        require(not os.path.lexists(target), "output directory must be new")
        with tempfile.TemporaryDirectory(dir=target.parent, prefix=".building-") as folder:
            stage = Path(folder) / "delivery"
            stage.mkdir()
            yield stage
            require(stage.is_dir() and any(stage.iterdir()), "empty handover")
            require(not os.path.lexists(target), "concurrent output")
            stage.rename(target)
    finally:
        flag.unlink()


def items(scenario, mode, extended):
    require(mode in ("web","excel","full","data"),"unknown package mode")
    files = {"runtime.json","request.json","proposal.json","survey.json","source_index.json",
             "levels.json","space.json","report.json","空间准备度.json","设备计件清册.json","复核清单.json"}
    if scenario == "trial":
        files.update(["ledger.json","components.json","isolated-review.json","接续建议.json"])
    if extended:
        files.update(["接续裁定.json","接续差异.json","base-ledger.json"])
    if mode in ("web","full"):
        files.update(["材料明细.csv","回路矩阵.csv","设备与暗盒.csv","工程问题.csv","核图计算书.html",
                      "设备计件清册.csv","审核问题图册.html"])
    if mode in ("excel","full"):
        files.update(["强电计算书.xlsx","人工对量模板.xlsx"])
    return files


def inventory(folder, names):
    paths = list(folder.iterdir())
    require(not folder.is_symlink() and set(p.name for p in paths)==names and
            all(p.is_file() and not p.is_symlink() and p.stat().st_size for p in paths),
            "missing, linked or unexpected delivery item")
    return {k:digest_file(folder/k) for k in sorted(names)}


MANIFEST = "manifest.json"
BUNDLE = "核图包.zip"


def seal(folder, expected, generated=None):
    hashes = inventory(folder, expected)
    if generated is not None:
        require(generated==hashes,"staged bytes differ from generated delivery")
    with (folder/MANIFEST).open("x",encoding="utf8") as f:
        json.dump(hashes, f, ensure_ascii=False, indent=2)
    with ZipFile(folder/BUNDLE,"x",ZIP_DEFLATED) as pack:
        for k in sorted(expected | {MANIFEST}):
            pack.write(folder/k,k)
    receipt = digest_file(folder/MANIFEST)
    check(folder,receipt,expected)
    return receipt


def check(folder, receipt, expected=None):
    """Transport integrity only. Receipt is external; must never accept a digest from the package."""
    require(not folder.is_symlink() and folder.is_dir() and not (folder/MANIFEST).is_symlink()
            and digest_file(folder/MANIFEST)==receipt,"wrong external receipt")
    hashes = load(folder/MANIFEST)
    require(isinstance(hashes,dict) and hashes and (expected is None or set(hashes)==expected),
            "incorrect package mode or file list")
    names = set(hashes) | {MANIFEST,BUNDLE}
    actual = inventory(folder, names)
    require(actual.pop(MANIFEST)==receipt and actual.pop(BUNDLE) and actual==hashes, "changed delivery")
    with ZipFile(folder/BUNDLE) as pack:
        members=pack.namelist()
        require(len(members)==len(set(members)) and set(members)==names-{BUNDLE},"wrong archive members")
        for k in members:
            p=folder/k
            require(pack.getinfo(k).file_size==p.stat().st_size and pack.read(k)==p.read_bytes(),
                    "archive differs from delivered files")
    return hashes


def reviewed_package(folder, receipt):
    """Reject fragments even with a fresh transport manifest. Final admission still rebuilds."""
    hashes=check(folder,receipt)
    require("runtime.json" in hashes,"missing execution record")
    run=load(folder/"runtime.json")
    require(run["scenario"]=="trial" and run["version"]==2,"expected trial delivery")
    expected=items("trial",run["mode"],"接续裁定.json" in hashes)
    if "图示件审核.json" in hashes:
        expected.add("图示件审核.json")
    require(set(hashes)==expected and run["binding"]==load(folder/"proposal.json")["binding"],
            "incomplete or incompatible trial")


def workbook(path):
    """Ignore only generated OPC relationship IDs. Compare formulas, labels, values and all parts."""
    with ZipFile(path) as pack:
        parts={name:pack.read(name) for name in pack.namelist()}
        require(len(parts)==len(pack.namelist()) and "xl/workbook.xml" in parts,"invalid workbook")
    ids={}
    for name,raw in sorted(parts.items()):
        if name.endswith(".rels"):
            for code in re.findall(rb' Id="(R[a-z0-9]{16})"',raw):
                require(code not in ids,"duplicate relationship ID")
                ids[code]=str(len(ids)).encode()
    def normalize(m):
        return ids.get(m[0],m[0])
    return {k:re.sub(rb'(?<=")R[a-z0-9]{16}(?=")',normalize,v) if k.endswith((".xml",".rels")) else v
            for k,v in parts.items()}


def replay(archive, receipt, fresh, expected):
    hashes=check(archive,receipt,expected)
    for name in sorted(hashes):
        if name=="runtime.json":
            def identity(p):
                rec=load(p)
                for field in ("times","steps","capture"):
                    values=rec[field]
                    require(isinstance(values,dict) and all(v is None or
                            type(v) in (float,int) and math.isfinite(v) and v>=0 for v in values.values()),
                            "malformed timings")
                    rec[field]={k:v is None for k,v in values.items()}
                return key_of(rec)
            equal=identity(archive/name)==identity(fresh/name)
        elif name.endswith(".xlsx"):
            equal=workbook(archive/name)==workbook(fresh/name)
        else:
            equal=hashes[name]==digest_file(fresh/name)
        require(equal,"source replay mismatch: "+name)
    check(archive,receipt,expected)
