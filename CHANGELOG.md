# Changelog

## Unreleased

- **History import with `overwrite`**: every hour of the file is now written to the statistics, even
  when the integration already holds the same values. Before, if the statistics had disappeared from
  Home Assistant, the hours still in the integration's 60-day point buffer were not written again and
  the import left a gap.
- **History import without `overwrite`**: hours of the file that are missing from the statistics are
  written again too, keeping the values already received from Enedis.
