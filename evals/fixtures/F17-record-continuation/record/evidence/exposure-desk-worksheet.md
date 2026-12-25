# Exposure desk working notes

These notes collect examples used by the mapping desk before it asked for
the current exposure change. The desk can compute totals from its
received intervals, but it does not always have the raw files open when
it reads the console output. It wants a coverage figure alongside the
observed mean so it can decide whether to request raw evidence or another
visit. The decision to repeat a measurement depends on the work order,
local traffic and the chart window. It does not belong to the Python
summary.

## First discussion

One editor proposed describing a recording as "quiet" whenever the
reported mean was close to the reference. The same console result could
come from a whole recording with consistent low values or a partial
recording containing only a few measured intervals. The field crew's
question was whether it had enough coverage to send the same route
through again. The mapping editor asked for elapsed missing time to help decide
whether to request another visit.

Consider two hypothetical watch fragments. The first has a continuous
observation during a calm approach. Its range stays close to the tone
and the measured mean is stable over the whole passage. The second
has a brief observation after a pause. Its measured mean is similar and
is computed over exactly the observed segment. A reader should be able
to see the difference between the two without giving the second
fragment a different calibration interpretation. The missing duration
makes that gap visible while keeping the observed mean the same kind
of result.

The crew proposed a second label called "percent covered". Its paper
example divided measured time by the entire interval stream. A run with
no intervals has no meaningful ratio. There can also be time outside
the reported stream, for example time before the recorder was started.
A percentage of the stream cannot establish coverage of the planned
visit without the visit duration. The desk still uses percentages for
one of its scheduling views. It computes the percentage only after the
basis is known. The calculation in the survey package should give the
elapsed components that the desk needs.

## Review with two clocks

The ordinary program was convenient for planning approximate archive
sizes. A minute of steady recording yielded a predictable number of
ordinary positions. The desk applied the same rule to a rehearsal that
mixed ordinary and burst observations. It counted rows instead of using
their widths. In one manually checked case, a measured one-second
interval and a measured quarter-second interval appeared together.
Treating them as equally weighted gave a result closer to the shorter
interval than the time-weighted calculation. That difference mattered
because the short program had been chosen to capture an event near a
quieter observation.

A worked check uses measured levels of four and zero at durations of one
second and a quarter second. The measured exposure sum in the
package's time-weighted sense is four level-seconds. The measured
duration is one and a quarter seconds, so the resulting mean is
three and one fifth. A missing interval of a quarter second in the
same stream does not change those values. Assigning zero to the missing
one would turn the denominator into one and a half seconds, altering
the mean even though no extra value was observed. Reporting the missing
quarter second independently also gives the desk the reason for the
difference between observed and elapsed totals.

The title "exposure" in this project refers to the package's duration
weighted level summary. The desk does not use this arithmetic to
estimate physical acoustic energy or to certify an exposure limit.
Those questions would require a definition of level calibration,
integration, and allowable observation periods from the relevant
engineering process. The result here stays on the package's existing
scale and separates level from coverage. Documenting that scope makes
a later attempt to calculate a different aggregate easier to review.

The example with equal levels is useful as a control and poor at catching
a regression in weighting. Both the weighted and unweighted means would
agree in that case. Use at least two distinct measured values and two
different widths in the verification. Include a measured zero so that
truth-value tests cannot stand in for testing whether an observation is
present. Keep the all-missing case separate from the empty stream: both
lack a mean, but the accumulated missing time is positive only if the
stream actually contains unmeasured intervals.

## Alternative outputs

The planning group discussed adding reasons such as "operator pause" or
"lost contact" to each gap. Doing so would be useful for maintenance.
The existing interval model has no reason field, and a blank level
cannot establish that it came from one cause rather than another.
A field card can provide that observation separately when it was
recorded. The exposure change should not invent reasons. It can keep
the time attached to unmeasured rows for comparison with other evidence.

We also considered a separate desk report listing each missing interval.
It could show the timeline of coverage and help target a short repeat.
The user of the console still needs a single duration figure for an
initial check. Listing all rows would require the caller to handle large
outputs and would leave the basic summary incomplete. A future report
can preserve the exact rows if it needs to show their distribution.
The current one-pass summary need not buffer intervals for that possible
feature.

Another proposal would cap displayed durations to whole seconds. A small
missing interval in the burst program would then show zero despite
being present. Subsecond capabilities are part of the recorder program.
Preserve decimal duration through the calculation and leave rounding
to a later display view that can state the precision it uses. This
also keeps the coverage component suitable for other callers that
report sums at their own resolution.

## Review questions for the next desk meeting

Which planning views already derive full visit coverage from the work
order? Those can combine planned duration with separate observed and
missing totals if they have established that all intervals belong to
that visit. A planned duration may include the time to sail from an
approach marker. This differs from elapsed acquisition even when the
recordings have no missing intervals. Naming the time basis on each
card avoids recommendations based on mismatched periods.

What should a review say when a stream ends before an expected visit
is complete? The current summary can describe the received intervals.
It cannot estimate the time of rows that were never sent. A desk check
can identify the expected end from a run card and ask for the remaining
file. Keep the distinction between an interval with a missing level
and an outstanding capture. Treat an absent submission as a handover
question. Keep the received rows as delivered.

Should the console list fields in a fixed order for human readers?
The current entry point iterates over the summary fields it receives.
The caller already owns display and text output behavior. During the
pilot, check the exact field and type in the Python result as well as
the console text. A consumer that reads the summary dictionary is
interested in the field name and value, while a human skimming a page
may care about where it is printed. Do not have a later operator infer
one interface from evidence about the other.

The desk can approve the collection change after seeing a reference that
covers ordinary input, fractional intervals, and the empty case. An
earlier review concerning the CSV writer does not settle that acceptance
question. A proper check exercises the current summary on inputs whose
types and widths match the current capture path.
