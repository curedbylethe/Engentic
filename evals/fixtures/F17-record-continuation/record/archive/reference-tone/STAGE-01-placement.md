# Stage 01: Bench placement

requires: none; required by: stage 02.

## Scope

Build a repeatable support geometry for the lab reference run. Use the tank
driver, the soft cradle and a positioning guide that can be removed between
preparations. Save the two swap trials and the nominal bench floor in the
lab binder. Compare steady segments rather than the turn-on transient.

## Acceptance criteria covered

The geometry card identifies the driver mount, both preparation supports,
the cable path, immersion depth, driver program and measurement window.
A fresh operator can recover the placement with the bench ruler. The
repeatability check confirms the measured effect follows the support in
the stiff-coupling trial. The approved setup uses the soft mounting on
both positions.

## Dependencies

Lab technicians own the reference driver and the hardware setup. The rack
labels have serial numbers and hold-shelf designations. A short equipment
code can be reassigned after a repair, so the trial uses the serial from
the underside of each unit. The exchange code supplies no bench controls.

## Gaps resolved here

Add a fixed rail mark and separate the elapsed settling window from the
duration used to measure the reference. Include a cradle photo taken with
the bench ruler visible. Mark the cable position in the same picture so
the reader can see whether the weight of the cable pulled on the unit.

## Context

The trial began after the tank filled to the witness line. The first
condition used the soft cradle on the upstream rail and the hard support
on the downstream rail. The driver generated the reference tone with its
usual ramp up. A lab operator marked the turn-on edge but left it outside
the comparison interval. We kept four five-second settled windows with a
short gap between them. The cradle trace wandered with the pump startup
near the end of one window, so the reviewer required a second run with
the pump idle. The stiff support still measured higher in the steady part.

To separate support from position, the operator moved each instrument to
the opposite cradle spot after exchanging the mounts. The tank driver
kept the same settings. The lab found the higher relative reading on the
other instrument. That result rejected an adjustment to either receiver's
gain based on the first comparison alone. It also exposed a blind spot
in the setup instruction, which had treated "supported by the rail" as
enough detail.

Repeatability on the approved supports was assessed against the display
increments. The operator read two preparations at the same gain and
found no persistent difference bigger than half a decibel. The result
does not provide an uncertainty budget for the sensor. It indicates that
the mounting bias visible in the hard support trial was no longer large
enough to matter for the ordinary equipment check. A narrower tolerance
would require the dedicated calibration service.

The lab exercised `tonebench compare --window settled` on its own rig.
The printed header showed identical driver settings on both traces and
different support labels in the swap. One saved trace had a spike at the
ramp onset and a much smoother five-second segment. If a reader sees the
result without the operator's note, use the header's selected window to
recover which segment contributed to the reported level. A paper plot
can start before that window for context.

We considered gluing pads to the rail. Soft material takes a compression
set when a probe is left in the tank overnight. An attached pad would be
hard to swap or inspect. The removable cradle lets the operator lift and
inspect the liner before returning the instrument to its slot. It also
gives each support its own location on the maintenance sheet.

A second rejected option was to let a handheld sounder choose the
longest flat segment automatically. The longest flat segment in an
interrupted run can occur after the driver shuts down. Its quiet level
is unsuitable as the tone reference. Require the operator to identify
when the driver was on, then read the portion after the settled marker.
Any automation should treat those two markers as inputs.

## Verification

Run the swap with the hard support, check the sign and magnitude against
both printed traces, then use two cradles and repeat the observation.
Record which windows were omitted and why. Use two operators for the
placement repeat.

## What the agent must not do

Keep support adjustments out of the survey reader and the exposure
summary. The measurements belong to the bench workflow.

## Definition of done

The comparison can be repeated after clearing the tank, and the equipment
card points to the exact accepted trace and geometry.

## Open questions carried

None.
