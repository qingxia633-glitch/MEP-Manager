"""Shared native-survey frame validation and create-only workflow output."""
import json
import os
import tempfile
from pathlib import Path


def frame_binding(survey, identity, drawing):
    from branch_purpose import _handle
    frame = survey["frame"]
    for field, tag in drawing["frame_tags"].items():
        observed = [a["v"] for a in frame["att"] if _handle(a["owner"]) == _handle(frame["h"]) and a["k"] == tag]
        if observed != [drawing[field]]:
            raise ValueError(f"unbound drawing frame field: {field}")
    if set(drawing["frame_tags"]) != {"drawing_id","building","revision","unit"} or drawing["unit"]!="mm":
        raise ValueError("millimetre frame, drawing, building and revision are required")
    for field in ("project_id","drawing_id","snapshot","parent_path","space"):
        if survey.get(field) != identity[field]:
            raise ValueError(f"native survey identity mismatch: {field}")


def write_new(path, data):
    payload = json.dumps(data,ensure_ascii=False,indent=2,allow_nan=False).encode("utf-8")+b"\n"
    write_bytes_new(path, payload)


def write_bytes_new(path, payload):
    path.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as stream:
        temp=Path(stream.name)
        try:
            stream.write(payload)
            stream.flush()
        except BaseException:
            stream.close()
            temp.unlink(missing_ok=True)
            raise
    try:
        os.link(temp,path)
    finally:
        temp.unlink()
