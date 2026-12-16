# Coolant model tuning (scored on held-out test trips)

Best shared setting: heat-to-coolant share 0.26, thermal mass x1.0.
Thermostat per car (from tune half): {'carobd': 86.0, 'opel': 95.0, 'kia': 84.0}
Heat-to-coolant share per car (from tune half, thermal mass x1): {'carobd': 0.28, 'opel': 0.28, 'kia': 0.22}

| car    | setting                            |   trips |   rmse_c |   warmup_err_pct |   warmup_abs_err_pct |   end_temp_diff_c |   reached_real |   reached_sim |
|:-------|:-----------------------------------|--------:|---------:|-----------------:|---------------------:|------------------:|---------------:|--------------:|
| carobd | before (fleet defaults)            |      33 |     4.1  |             -3.8 |                  7.9 |              3.08 |             33 |            33 |
| carobd | shared tuned + own thermostat      |      33 |     2.34 |             14.6 |                 15.6 |             -0.81 |             33 |            33 |
| carobd | own thermostat + own warm-up speed |      33 |     2.14 |              3.8 |                  6.5 |             -0.66 |             33 |            33 |
| opel   | before (fleet defaults)            |      80 |     6.42 |            -11.9 |                 12.4 |             -6.67 |             80 |            78 |
| opel   | shared tuned + own thermostat      |      80 |     3.27 |             -0.6 |                  5.7 |             -1.66 |             80 |            78 |
| opel   | own thermostat + own warm-up speed |      80 |     3.86 |             -6.2 |                  8.4 |             -1.58 |             80 |            78 |
| kia    | before (fleet defaults)            |       4 |     8.48 |              4.8 |                 14.4 |              6.54 |              4 |             4 |
| kia    | shared tuned + own thermostat      |       4 |     3.45 |             20.6 |                 20.6 |              0.67 |              4 |             4 |
| kia    | own thermostat + own warm-up speed |       4 |     3.71 |             43   |                 43   |              0.15 |              4 |             4 |