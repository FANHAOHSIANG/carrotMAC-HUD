"""In-memory Jetlink 0.11.2 protocol-3 contract check with no listener or vehicle."""
import argparse
import json
from pathlib import Path

import numpy as np
from jetlink import __version__, protocol
from jetlink.client import _whole_output
from jetlink.spec import spec_from_onnx

from rebuild import ADAPTED, require, verify_file

ROOT = Path(__file__).resolve().parent


def run(path):
    require((__version__, protocol.VERSION) == ("0.11.2", 3), "Need Jetlink 0.11.2 / protocol 3")
    # Only allow the pinned artifact before the upstream decoder sees model metadata.
    with path.open("rb") as f:
        verify_file(f, ADAPTED)
    spec = spec_from_onnx(str(path))
    require(spec.to_dict() == json.loads((ROOT / "jetlink.json").read_text()), "Unexpected Jetlink spec")
    require(len(spec.state_pairs) == 3 and spec.hidden_range == (2066, 18450), "History mismatch")
    require(spec.packed_nelem == 12 and spec.warped_shape == (2, 6, 128, 256), "Input mismatch")
    pixels = np.arange(spec.warped_nbytes, dtype=np.uint8).reshape(spec.warped_shape)
    packed = np.arange(12, dtype="<f4")
    request = protocol.pack_infer_req(37, protocol.Flag.RESET_QUEUES) + pixels.tobytes() + packed.tobytes()
    require(len(request) == spec.infer_req_nbytes == 393272, "Request size mismatch")
    require(protocol.unpack_infer_req(request) == (37, protocol.Flag.RESET_QUEUES), "Bad request header")
    sample = np.arange(spec.output_nelem, dtype="<f4")
    first, last = spec.hidden_range
    compact = np.concatenate([sample[:first], sample[last:]])
    reply = protocol.pack_infer_resp(37, protocol.Status.OK, 0, 0, 0) + compact.tobytes()
    require(protocol.unpack_infer_resp(reply)[:2] == (37, protocol.Status.OK), "Bad response header")
    require(len(reply) == spec.infer_resp_nbytes == 8292, "Response size mismatch")
    sample[first:last] = 0
    decoded = _whole_output(spec, np.frombuffer(reply, "<f4", offset=protocol.INFER_RESP_SIZE), False)
    require(np.array_equal(decoded, sample), "Hidden-state restoration mismatch")
    return dict(jetlink=__version__, protocol=protocol.VERSION, sha256=spec.sha256,
                request_bytes=len(request), compact_response_bytes=len(reply), reply_floats=spec.reply_nelem,
                history_pairs=spec.state_pairs, transport="in_memory", vehicle_qualified=False)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("model", type=Path)
    print(json.dumps(run(p.parse_args().model), indent=2))
