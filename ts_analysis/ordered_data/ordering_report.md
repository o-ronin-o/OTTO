# Ordering Sanity Report

- PASS  `no_duplicate_veh_ts`
- FAIL  `dt_s_is_1s_inside_trips`
- PASS  `dt_s_bad_rows`
- PASS  `dt_s_bad_trips`
- PASS  `no_trip_overlap`
- FAIL  `all_codes_cleared_or_censored`
- PASS  `fault_level_zero_before_start`
- PASS  `km_to_dtc_monotone_nonincreasing`
- PASS  `windows_nonoverlapping`
- PASS  `split_is_per_car`

## File shapes

- `ts_sorted`: 701,154 rows × 40 cols
- `trips`: 1,002 rows × 11 cols
- `ts_with_windows`: 701,154 rows × 41 cols
- `ts_with_events`: 701,154 rows × 43 cols
- `fault_timeline`: 701,154 rows × 47 cols
- `windows_agg`: 2,828 rows × 67 cols

## Split counts (by car)

split
test     1
train    6
val      1