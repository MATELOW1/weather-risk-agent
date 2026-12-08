# Architecture

> Draft: the full document (components, data flow, repo structure, storage, scoring) is task T21.
> Notes recorded so far are below.

## Assumptions & limitations

- **Confidence (high / medium / low) is the LLM's own judgment**, guided by a rubric in the
  system prompt: high = answered directly from tool data, medium = needed interpretation or
  partial data, low = could not answer or out of scope. The schema only forces one of the three
  values; code sets it only in the fallback reply ("low").
  It measures **how directly the answer came from our data, not how reliable that data is**:
  it does not reflect capped inputs, partial years, or gridded-model vs. station error.
- **Storm hazard weights** (tornado 0.4, hail 0.3, strong wind 0.3) are an assumption: tornadoes
  are weighted highest because they do the most damage to a site. See DECISIONS.md D18.

## Next steps

- **Rule-based confidence:** code lowers the confidence when a tool returned an error, a caveat
  says a year is partial, or a cited score input is at its cap.
- **Date ranges in `weather_stat`:** optional start/end dates (or "last N days") instead of a
  calendar year, so "the last 12 months" can be answered. Days after the stored archive would
  come from the live API or be flagged in a caveat.
