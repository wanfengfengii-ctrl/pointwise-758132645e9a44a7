from dataclasses import dataclass

from program.draft import ProgramDraft


@dataclass(frozen=True)
class ScheduledSegment:
    position: int
    tick: int
    name: str
    text: str


def schedule_segments(draft: ProgramDraft) -> tuple[ScheduledSegment, ...]:
    ordered = sorted(draft.segments, key=lambda segment: (segment.tick, segment.position))
    return tuple(
        ScheduledSegment(segment.position, segment.tick, segment.name, segment.text)
        for segment in ordered
    )
