from air.buffer import read_live_occurrence
from air.emission import Emission, read_emission_watermark
from program.catalog import has_program
from return_live.custody import CustodySpan, prepare_custody
from return_live.ledger import read_switch_receipt, record_switch_receipt
from return_live.request import SwitchRequest, bind_switch_request, read_switch_request


BOUNDARY_ATTEMPTS = 3


def collect_custody(db, program, boundary, cutoff, archived):
    """Gather occurrence bodies from the replay archive and the live window.

    The archive is authoritative for everything the returning viewer has not
    formally confirmed; segments that have already rolled out of the live
    window but were never archived can only be reported as missing.
    """
    candidates = {}
    for item in archived:
        segment = item if isinstance(item, Emission) else Emission(**item)
        if boundary < segment.number <= cutoff:
            candidates.setdefault(segment.number, segment)
    for number in range(boundary + 1, cutoff + 1):
        if number in candidates:
            continue
        segment = read_live_occurrence(db, program, number)
        if segment is not None:
            candidates[number] = segment
    missing = [number for number in range(boundary + 1, cutoff + 1) if number not in candidates]
    return [candidates[number] for number in sorted(candidates)], missing


def switch(db, program, session, switch_id, snapshot, decide):
    requested = SwitchRequest(switch_id, program, session)
    with db:
        db.execute("BEGIN IMMEDIATE")
        request = read_switch_request(db, switch_id)
        if request is not None and request != requested:
            raise ValueError("switch_argument_mismatch")
        receipt = read_switch_receipt(db, switch_id)
        if receipt is not None:
            return receipt.response()
        if not has_program(db, program):
            raise KeyError("unknown_program")

        watermark = read_emission_watermark(db, program)
        for _ in range(BOUNDARY_ATTEMPTS):
            view = snapshot(program, session, watermark)
            if view is None:
                # Bind even while the peer is unreachable so that a retry with
                # the same id but different arguments is rejected later.
                request = bind_switch_request(db, program, session, switch_id)
                return request.pending(reason="replay_unavailable")
            if view["status"] != "ready":
                raise KeyError("unknown_session")
            request = bind_switch_request(db, program, session, switch_id)

            committed = view["switch_id"] is not None
            if committed:
                if view["switch_id"] != switch_id:
                    raise ValueError("replay_handed_off")
                # A previous attempt committed the handoff but the reply was
                # lost: reuse the original boundary and cutoff.
                boundary, cutoff = view["confirmed_through"], view["cutoff"]
            else:
                boundary, cutoff = view["confirmed_through"], watermark
                if boundary > cutoff:
                    return request.pending(reason="cutoff_before_cursor")

            candidates, missing = collect_custody(
                db, program, boundary, cutoff, view.get("segments", ()),
            )
            if missing:
                return request.pending(reason="missing_custody", missing=missing)
            span = CustodySpan(switch_id, boundary, cutoff)

            if not committed:
                decision = decide(request, span)
                if decision is None:
                    return request.pending(reason="decision_unavailable")
                if decision["status"] == "boundary_changed":
                    watermark = read_emission_watermark(db, program)
                    continue
                if decision["status"] != "committed":
                    raise ValueError(decision["status"])
                if (decision.get("confirmed_through"), decision.get("cutoff")) != (boundary, cutoff):
                    watermark = read_emission_watermark(db, program)
                    continue

            prepared, _ = prepare_custody(db, request, boundary, cutoff, candidates)
            return record_switch_receipt(db, request, prepared).response()

        return request.pending(reason="boundary_changed")
