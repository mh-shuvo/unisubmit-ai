# UniSubmit AI v10.7

A required section whose title the guideline writes in brackets is found again
(DEF-053).

## Upgrade steps

- Nothing to run: no migration and no new settings. Rebuild the `app` and
  `worker` images.
- Results already stored do not change; a submission gets the corrected check
  at its next validation.

## Validation (DEF-053)

- A `required_section` target such as `Chapter 5 (Conclusion and Future Work)`
  or `5.2 (Limitations)` normalised to an empty name, so the rule failed every
  thesis. When only a number is left outside the brackets, the words inside
  them are now kept as the title.
- Targets with a real qualifier, such as `Abstract (M.S. thesis)`, match as
  before.
