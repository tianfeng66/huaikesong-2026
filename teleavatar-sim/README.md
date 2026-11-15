# TA2 MuJoCo Simulation

Local CPU-oriented MuJoCo simulation and training-platform prototype for the TeleAvatar 2.

## Scope

- MuJoCo physics scene construction and physics qualification gates
- Contact-profile and fixed-tool/reach diagnostics
- Scripted free-object grasp/transfer fixture with release validation
- Native visual episode export and local LeRobot v0.4.4 round-trip validation
- Gymnasium reach prototype and CPU PPO/behavior-cloning experiments

This repository snapshot is **not** a calibrated 1:1 digital twin. It does not claim real-robot validation, calibrated onboard cameras, or a production VLA policy. Downloaded meshes, archives, generated outputs, and experiment checkpoints are intentionally excluded.

## Local execution

Use `uv run` with the PEP 723 scripts under `scripts/`. Run the test suite with the dependencies declared by the scripts, for example:

```bash
uv run --with mujoco --with gymnasium --with pytest python -I -m pytest tests
```

The default safety gates reject unqualified collision scenes before training or action replay.
