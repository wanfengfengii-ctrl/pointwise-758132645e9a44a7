from air.emission import read_emission_watermark
from program.catalog import has_program
from return_live.custody import CustodySpan, prepare_custody
from return_live.ledger import read_switch_receipt, record_switch_receipt
from return_live.request import SwitchRequest, bind_switch_request, read_switch_request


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

        cutoff = read_emission_watermark(db, program)
        view = snapshot(program, session, cutoff)
        if view is None:
            return requested.pending(reason="replay_unavailable")
        if view["status"] == "unknown_session":
            raise KeyError("unknown_session")
        if view["switch_id"] is not None:
            raise ValueError("replay_handed_off")
        request = bind_switch_request(db, program, session, switch_id)
        boundary = view["confirmed_through"]
        if boundary > cutoff:
            return request.pending(reason="cutoff_before_cursor")

        notice = CustodySpan(switch_id, boundary, cutoff)
        decision = decide(request, notice)
        if decision is None:
            return request.pending(reason="decision_unavailable")
        if decision["status"] == "boundary_changed":
            return request.pending(reason="boundary_changed")
        if decision["status"] != "committed":
            raise ValueError(decision["status"])

        span, _ = prepare_custody(db, request, cutoff, cutoff, ())
        return record_switch_receipt(db, request, span).response()
