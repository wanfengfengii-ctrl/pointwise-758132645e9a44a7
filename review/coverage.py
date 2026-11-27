from dataclasses import asdict, dataclass

from replay.confirm import ConfirmationReceipt
from return_live.resume import ResumedDelivery


@dataclass(frozen=True, order=True)
class DeliverySource:
    number: int
    kind: str
    receipt_id: str


@dataclass(frozen=True)
class CoverageInterval:
    first: int
    last: int
    sources: tuple[DeliverySource, ...]


def build_coverage(confirmed: list[ConfirmationReceipt], resumed: list[ResumedDelivery]):
    sessions = {}
    for record in confirmed:
        sessions.setdefault(record.session, set()).add(
            DeliverySource(record.confirmed_through, 'confirmation', record.confirm_id)
        )
    for record in resumed:
        sessions.setdefault(record.session, set()).add(
            DeliverySource(record.number, record.source, record.switch_id)
        )

    coverage = []
    for session, facts in sorted(sessions.items()):
        spans = []
        batch = []
        for fact in sorted(facts):
            if batch and fact.number > batch[-1].number + 1:
                spans.append(CoverageInterval(batch[0].number, batch[-1].number, tuple(batch)))
                batch = []
            batch.append(fact)
        if batch:
            spans.append(CoverageInterval(batch[0].number, batch[-1].number, tuple(batch)))
        coverage.append({'session': session, 'intervals': [asdict(span) for span in spans]})
    return coverage
