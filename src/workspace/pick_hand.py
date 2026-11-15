"""Choose the grasping hand from where the sandbag is in the head camera. Read-only: nothing moves.
Prints 'HAND left u=0.41' or 'HAND right u=0.62'; exit 1 when the sandbag is not seen.
Split u=0.51 comes from frame 0 of the 154 adam_v3 episodes (right-hand u 0.50-0.80, left-hand u 0.33-0.51)."""
import sys, time
from pathlib import Path
import numpy as np
HERE = Path(__file__).resolve().parent; sys.path.insert(0, str(HERE)); sys.path.insert(0, "/app")
from sandbag_locator import locate
from enter_workspace import _fit
SPLIT_U = 0.51


def main():
    from examples.teleavatar_v2.rtp_video_interface import RTPH265VideoInterface
    video = RTPH265VideoInterface(port=8890, payload=96, decode_backend="va"); video.start()
    try:
        if not video.wait_for_initial_data(timeout=15.0):
            print("NO VIDEO"); return 2
        us = []; t0 = time.monotonic()
        while time.monotonic() - t0 < 2.0:
            time.sleep(0.1); imgs, _ = video.get_latest_images_with_timestamps()
            L, R = imgs.get("head_left_eye"), imgs.get("head_right_eye")
            if L is None or R is None: continue
            det = locate(np.hstack([_fit(L), _fit(R)]))
            if det["found"]: us.append(det["u"])
        if len(us) < 3:
            print("SANDBAG NOT SEEN"); return 1
        u = float(np.median(us)); print(f"HAND {'right' if u > SPLIT_U else 'left'} u={u:.3f}"); return 0
    finally:
        video.stop()


if __name__ == "__main__":
    sys.exit(main())
