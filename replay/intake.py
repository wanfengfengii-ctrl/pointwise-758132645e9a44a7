from dataclasses import asdict, dataclass

from air.emission import Emission
from replay.archive import store_archived_emission


@dataclass(frozen=True)
class ArchiveAcknowledgment:
    program: str
    number: int
    digest: str

    def response(self):
        return {'status': 'archived', **asdict(self)}


def accept_emission(db, emission: Emission, issued_digest):
    digest = emission.digest()
    if issued_digest != digest:
        raise ValueError('unverified_emission')
    store_archived_emission(db, emission)
    return ArchiveAcknowledgment(emission.program, emission.number, digest)
