from dataclasses import dataclass


MAX_INTEGER = 2**63 - 2


def checked_integer(value, field, minimum=0):
    if type(value) is not int or not minimum <= value <= MAX_INTEGER:
        raise ValueError(f'invalid_{field}')
    return value


def checked_text(value, field):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f'invalid_{field}')
    try:
        value.encode('utf-8')
    except UnicodeEncodeError as error:
        raise ValueError(f'invalid_{field}') from error
    return value


@dataclass(frozen=True)
class DraftSegment:
    position: int
    tick: int
    name: str
    text: str


@dataclass(frozen=True)
class ProgramDraft:
    program: str
    segments: tuple[DraftSegment, ...]


def parse_draft(program, segments):
    program = checked_text(program, 'program')
    if not isinstance(segments, list) or not segments:
        raise ValueError('invalid_segments')
    draft = []
    for position, segment in enumerate(segments, 1):
        if not isinstance(segment, dict):
            raise ValueError('invalid_segment')
        draft.append(DraftSegment(
            position,
            checked_integer(segment.get('tick'), 'tick'),
            checked_text(segment.get('name'), 'name'),
            checked_text(segment.get('text'), 'text'),
        ))
    return ProgramDraft(program, tuple(draft))
