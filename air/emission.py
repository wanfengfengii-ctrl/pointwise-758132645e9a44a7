from dataclasses import asdict, dataclass
import hashlib
import json


@dataclass(frozen=True)
class Emission:
    program: str
    number: int
    tick: int
    position: int
    name: str
    text: str

    def encode(self):
        return json.dumps(asdict(self), sort_keys=True, separators=(',', ':'))

    @classmethod
    def decode(cls, body):
        return cls(**json.loads(body))

    def digest(self):
        return hashlib.sha256(self.encode().encode('ascii')).hexdigest()


def initialize_emissions(db):
    db.execute('''
        CREATE TABLE IF NOT EXISTS emissions (
            program TEXT NOT NULL, number INTEGER NOT NULL, digest TEXT NOT NULL,
            PRIMARY KEY (program, number)
        )
    ''')


def read_emission_watermark(db, program):
    return db.execute(
        'SELECT COALESCE(MAX(number), 0) FROM emissions WHERE program = ?', (program,)
    ).fetchone()[0]


def read_emission_digests(db, program, after, through):
    return dict(db.execute('''
        SELECT number, digest FROM emissions
        WHERE program = ? AND number > ? AND number <= ?
    ''', (program, after, through)))


def append_emissions(db, program, segments):
    first = read_emission_watermark(db, program) + 1
    emissions = [
        Emission(program, number, segment.tick, segment.position, segment.name, segment.text)
        for number, segment in enumerate(segments, first)
    ]
    db.executemany('INSERT INTO emissions VALUES (?, ?, ?)', (
        (item.program, item.number, item.digest()) for item in emissions
    ))
    return emissions
