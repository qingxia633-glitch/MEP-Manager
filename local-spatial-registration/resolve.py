"""Replay one explicitly scoped registration and its native endpoint queries."""
import argparse
import json
from pathlib import Path

from native_frame import NativeFrame, content_hash
from registration import Registration, require


def resolve(request):
    kind = request.get('witness_kind','polyline_vertices')
    require(kind in ('polyline_vertices','native_axis_lines'),'unknown_witness_kind')
    axes = kind == 'native_axis_lines'
    frames = [NativeFrame(request['project_id'], request[k], axis_lines=axes) for k in ('source','target')]
    frame_ids = [content_hash(f.identity) for f in frames]
    require(frame_ids==request['reviewed_frame_ids'], 'reviewed_frame_or_direction_mismatch')
    reg = Registration(*frames, request['selections'], request['policy'], axis_lines=axes)
    result = reg.report()
    result['frame_ids'] = frame_ids
    result['projections'] = []
    for query in request.get('queries', []):
        side = query['side']
        require(side in ('source','target'),'invalid_direction')
        i = int(side=='target')
        require(query['frame_id']==frame_ids[i], 'foreign_query_frame')
        proj = reg.project(side,frames[i].identity,query['endpoints'])
        result['projections'].append(dict(proj, query_ref=query['reference']))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input',required=True,type=Path)
    parser.add_argument('--output',required=True,type=Path)
    args = parser.parse_args()
    try:
        result=resolve(json.loads(args.input.read_text(encoding='utf-8-sig')))
    except (ArithmeticError, ValueError, KeyError, TypeError, IndexError, OverflowError, OSError) as exc:
        result=dict(LocalCrossDisciplineRegistrationVersion=1,geometric_correspondence='unresolved',
                    local_registration='blocked',floor_identity='unresolved',sheet_identity='unresolved',
                    drawing_release_applicability='unknown',engineering_applicability='unresolved',
                    reason=str(exc),quantity_eligibility='blocked')
    with args.output.open('x',encoding='utf8') as f:
        json.dump(result,f,ensure_ascii=False,indent=2,allow_nan=False)
        f.write('\n')
    return int(result['local_registration']=='blocked')


if __name__=='__main__':
    raise SystemExit(main())
