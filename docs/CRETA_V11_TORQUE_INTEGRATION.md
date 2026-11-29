# Creta v11 — GPS HUD + selectable torque tuning

This integration combines the GPS speed HUD with the validated custom torque controller and its onroad diagnostic/tuning panel. The sound customization was already present on `0-halfeld` and is not duplicated.

## Controller selection

- The onroad HUD retains the GPS/EXT/odometry display. Tap **TUNE** to open the full-screen torque tuning panel; tap **HUD** to return to the normal HUD.
- The panel's **CUSTOM OFF / CUSTOM ON** button requests the selected controller.
- Mode selection is allowed only when OpenPilot is disengaged and the car is stationary (less than 0.1 m/s). `controlsd` applies changes only under those same conditions, and resets both PID controllers when switching.
- The persistent Boolean `TorqueTuneEnabled` defaults to false (stock).
- When false, `controlsd` uses the unchanged `LatControlTorque` implementation from `latcontrol_torque.py`, with standard live torque parameters. `TorqueTuneOverride` does not affect the stock controller.
- When true, `controlsd` uses `LatControlTorqueTuned` in `latcontrol_torque_tuned.py`, copied from the user-tested `creta-v11-tune` implementation. Its P/I/D/FF adjustments, requested-lateral-acceleration history, jerk compensation and control reporting are preserved.

## Custom tuning values

The tuning panel uses the existing JSON parameter `TorqueTuneOverride`, storing `latAccelFactor`, `friction`, `maxLatAccel`, `kpScale`, `kiScale`, `kdGain` and `ffScale`. Values remain persistent across controller mode changes; changes only affect the **custom** controller, never the stock controller. Reset clears the override and returns the custom controller to its default gains and live torque parameters.

The custom controller applies the lateral acceleration cap only when there is an enabled, valid override. Override JSON is polled approximately every 0.2 s and range-checked. Invalid values are ignored.

The full-screen tuning panel retains real-time P/I/D/FF visualization, steering-wheel animation, and plus/minus tuning controls. Adjustment buttons are disabled while stock mode is selected. Safety alerts remain visible above the panel.

## Verification and safety

The original custom tune was road-tested by the user **on its source branch**. This merged implementation, new mode-selection logic, and UI integration have **not** been validated on a vehicle by that testing. Validate the combined branch on a simulator/replay and a parked vehicle before any controlled-road testing. Successful build and static analysis do not constitute on-vehicle validation.

The onroad speed source display is informational; the GPS HUD does not replace the vehicle speed used by the lateral controller. More details are in `docs/CRETA_V11_GPS_HUD.md`.
