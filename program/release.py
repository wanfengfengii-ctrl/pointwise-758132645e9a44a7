from dataclasses import asdict

from program.catalog import store_sheet
from program.draft import parse_draft
from program.timing import schedule_segments


def publish(db, program, segments):
    draft = parse_draft(program, segments)
    sheet = store_sheet(db, draft.program, schedule_segments(draft))
    return {'status': 'published', **asdict(sheet)}
