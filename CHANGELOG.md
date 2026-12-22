# Changelog

## Unreleased

- **History import with `overwrite`**: every hour of the file is now written to the statistics, even
  when the integration already holds the same values. Before, if the statistics had disappeared from
  Home Assistant, the hours still in the integration's 60-day point buffer were not written again and
  the import left a gap.
- **History import without `overwrite`**: hours of the file that are missing from the statistics are
  written again too, keeping the values already received from Enedis.
- **Mixed steps**: points of different steps covering the same period (a 30-minute history file over a
  5-minute curve, or the reverse) were added up, so the hour was over-counted. A point now takes the
  place of everything it covers, for the publications as for the import with `overwrite`; without
  `overwrite`, the file only fills the periods that the points already received do not cover. A point
  covered only in part keeps the rest of its period, at the same mean power. Hours already over-counted
  are not repaired by the update itself: import the history file again with `overwrite`.
