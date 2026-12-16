# LiU engine bench checks

## 1. Leak physics

| run            |   pr_mid |   share |   leak_gs |   n |   healthy_runs_disagree_pct |   orifice_law |   orifice_pred_gs |   needed_trim_pct |
|:---------------|---------:|--------:|----------:|----:|----------------------------:|--------------:|------------------:|------------------:|
| wltp_f_iml_4mm |    0.2   |   0.146 |     0.604 | 195 |                         3.2 |         1     |             0.949 |            17.158 |
| wltp_f_iml_4mm |    0.3   |   0.258 |     0.949 | 455 |                         2.2 |         1     |             0.949 |            34.819 |
| wltp_f_iml_4mm |    0.4   |   0.119 |     1.09  |  42 |                         0.8 |         1     |             0.949 |            13.462 |
| wltp_f_iml_4mm |    0.525 |   0.097 |     1.088 |  35 |                         0.5 |         1     |             0.949 |            10.791 |
| wltp_f_iml_4mm |    0.675 |   0.076 |     1.25  |  48 |                         1.5 |         0.952 |             0.903 |             8.193 |
| wltp_f_iml_4mm |    0.825 |   0.038 |     0.808 |  80 |                        -1.2 |         0.78  |             0.74  |             3.904 |
| wltp_f_iml_4mm |    0.95  |  -0.005 |    -0.171 |   4 |                         0.7 |         0.45  |             0.427 |            -0.452 |
| wltp_f_iml_6mm |    0.2   |  -0.025 |    -0.053 |  42 |                         3.2 |         1     |             1.833 |            -2.444 |
| wltp_f_iml_6mm |    0.3   |   0.279 |     1.833 | 348 |                         2.2 |         1     |             1.833 |            38.776 |
| wltp_f_iml_6mm |    0.4   |   0.374 |     1.281 | 286 |                         0.8 |         1     |             1.833 |            59.653 |
| wltp_f_iml_6mm |    0.525 |   0.193 |     2.229 |  40 |                         0.5 |         1     |             1.833 |            23.91  |
| wltp_f_iml_6mm |    0.675 |   0.144 |     2.427 |  48 |                         1.5 |         0.952 |             1.746 |            16.773 |
| wltp_f_iml_6mm |    0.825 |   0.083 |     1.996 |  65 |                        -1.2 |         0.78  |             1.43  |             9.108 |
| wltp_f_iml_6mm |    0.95  |   0.016 |     0.624 |   3 |                         0.7 |         0.45  |             0.825 |             1.595 |

## 2. Normal-only anomaly detector (no fault seen in training)

Two training sets (A, B), each two healthy runs; the third healthy run is held out.

Run-level rule: alarm when more than 20% of a run's seconds are flagged.

| fault_size   |   runs |   run_alarms |   flagged_seconds_median |
|:-------------|-------:|-------------:|-------------------------:|
| 10%          |     24 |           24 |                   0.923  |
| 15%          |     24 |           24 |                   0.938  |
| 5%           |     24 |           20 |                   0.8245 |
| healthy      |      2 |            0 |                   0.073  |
| leak 4 mm    |      2 |            2 |                   0.708  |
| leak 6 mm    |      2 |            2 |                   0.842  |

| train   | kind    |   runs |   flagged |   flagged_seconds |
|:--------|:--------|-------:|----------:|------------------:|
| A       | healthy |      1 |         1 |            0.114  |
| A       | iml     |      2 |         2 |            0.813  |
| A       | pic     |     12 |        12 |            0.947  |
| A       | pim     |     12 |        12 |            0.928  |
| A       | waf     |     12 |        12 |            0.8775 |
| B       | healthy |      1 |         1 |            0.032  |
| B       | iml     |      2 |         2 |            0.737  |
| B       | pic     |     12 |        12 |            0.9455 |
| B       | pim     |     12 |        12 |            0.9175 |
| B       | waf     |     12 |        12 |            0.8405 |

| run                  | kind    |   healthy |   flagged |   flagged_share |   first_flag_s | strongest_residual   | train   | fault_size   |   run_alarm |
|:---------------------|:--------|----------:|----------:|----------------:|---------------:|:---------------------|:--------|:-------------|------------:|
| ftp75city2_f_pic_085 | pic     |         0 |         1 |           0.972 |             21 | pic                  | A       | 15%          |           1 |
| ftp75city2_f_pic_090 | pic     |         0 |         1 |           0.972 |             22 | pic                  | A       | 10%          |           1 |
| ftp75city2_f_pic_095 | pic     |         0 |         1 |           0.965 |             27 | pic                  | A       | 5%           |           1 |
| ftp75city2_f_pic_105 | pic     |         0 |         1 |           0.971 |             22 | map                  | A       | 5%           |           1 |
| ftp75city2_f_pic_110 | pic     |         0 |         1 |           0.973 |             21 | map                  | A       | 10%          |           1 |
| ftp75city2_f_pic_115 | pic     |         0 |         1 |           0.974 |             20 | map                  | A       | 15%          |           1 |
| ftp75city2_f_pim_085 | pim     |         0 |         1 |           0.967 |             25 | map                  | A       | 15%          |           1 |
| ftp75city2_f_pim_090 | pim     |         0 |         1 |           0.956 |             34 | map                  | A       | 10%          |           1 |
| ftp75city2_f_pim_095 | pim     |         0 |         1 |           0.962 |             29 | map                  | A       | 5%           |           1 |
| ftp75city2_f_pim_105 | pim     |         0 |         1 |           0.75  |             37 | map                  | A       | 5%           |           1 |
| ftp75city2_f_pim_110 | pim     |         0 |         1 |           0.959 |             31 | map                  | A       | 10%          |           1 |
| ftp75city2_f_pim_115 | pim     |         0 |         1 |           0.963 |             28 | map                  | A       | 15%          |           1 |
| ftp75city2_f_waf_085 | waf     |         0 |         1 |           0.959 |             32 | maf                  | A       | 15%          |           1 |
| ftp75city2_f_waf_090 | waf     |         0 |         1 |           0.924 |             37 | maf                  | A       | 10%          |           1 |
| ftp75city2_f_waf_095 | waf     |         0 |         1 |           0.344 |             42 | maf                  | A       | 5%           |           1 |
| ftp75city2_f_waf_105 | waf     |         0 |         1 |           0.391 |             27 | map                  | A       | 5%           |           1 |
| ftp75city2_f_waf_110 | waf     |         0 |         1 |           0.922 |             26 | map                  | A       | 10%          |           1 |
| ftp75city2_f_waf_115 | waf     |         0 |         1 |           0.964 |             27 | maf                  | A       | 15%          |           1 |
| wltp_f_iml_4mm       | iml     |         0 |         1 |           0.751 |            141 | map                  | A       | leak 4 mm    |           1 |
| wltp_f_iml_6mm       | iml     |         0 |         1 |           0.875 |            137 | map                  | A       | leak 6 mm    |           1 |
| wltp_f_pic_085       | pic     |         0 |         1 |           0.921 |            143 | pic                  | A       | 15%          |           1 |
| wltp_f_pic_090       | pic     |         0 |         1 |           0.921 |             90 | pic                  | A       | 10%          |           1 |
| wltp_f_pic_095       | pic     |         0 |         1 |           0.905 |            147 | pic                  | A       | 5%           |           1 |
| wltp_f_pic_105       | pic     |         0 |         1 |           0.92  |            144 | map                  | A       | 5%           |           1 |
| wltp_f_pic_110       | pic     |         0 |         1 |           0.929 |             39 | map                  | A       | 10%          |           1 |
| wltp_f_pic_115       | pic     |         0 |         1 |           0.928 |             34 | map                  | A       | 15%          |           1 |
| wltp_f_pim_085       | pim     |         0 |         1 |           0.937 |             28 | map                  | A       | 15%          |           1 |
| wltp_f_pim_090       | pim     |         0 |         1 |           0.88  |            216 | map                  | A       | 10%          |           1 |
| wltp_f_pim_095       | pim     |         0 |         1 |           0.84  |            154 | map                  | A       | 5%           |           1 |
| wltp_f_pim_105       | pim     |         0 |         1 |           0.918 |            148 | map                  | A       | 5%           |           1 |
| wltp_f_pim_110       | pim     |         0 |         1 |           0.919 |            146 | map                  | A       | 10%          |           1 |
| wltp_f_pim_115       | pim     |         0 |         1 |           0.919 |            146 | map                  | A       | 15%          |           1 |
| wltp_f_waf_085       | waf     |         0 |         1 |           0.902 |            155 | maf                  | A       | 15%          |           1 |
| wltp_f_waf_090       | waf     |         0 |         1 |           0.853 |            154 | maf                  | A       | 10%          |           1 |
| wltp_f_waf_095       | waf     |         0 |         1 |           0.45  |            156 | maf                  | A       | 5%           |           1 |
| wltp_f_waf_105       | waf     |         0 |         1 |           0.144 |            164 | map                  | A       | 5%           |           0 |
| wltp_f_waf_110       | waf     |         0 |         1 |           0.747 |            150 | maf                  | A       | 10%          |           1 |
| wltp_f_waf_115       | waf     |         0 |         1 |           0.904 |            146 | maf                  | A       | 15%          |           1 |
| wltp_NF_2            | healthy |         1 |         1 |           0.114 |             34 | map                  | A       | healthy      |           0 |
| ftp75city2_f_pic_085 | pic     |         0 |         1 |           0.969 |             23 | pic                  | B       | 15%          |           1 |
| ftp75city2_f_pic_090 | pic     |         0 |         1 |           0.969 |             24 | pic                  | B       | 10%          |           1 |
| ftp75city2_f_pic_095 | pic     |         0 |         1 |           0.96  |             31 | pic                  | B       | 5%           |           1 |
| ftp75city2_f_pic_105 | pic     |         0 |         1 |           0.971 |             22 | map                  | B       | 5%           |           1 |
| ftp75city2_f_pic_110 | pic     |         0 |         1 |           0.972 |             22 | map                  | B       | 10%          |           1 |
| ftp75city2_f_pic_115 | pic     |         0 |         1 |           0.972 |             21 | map                  | B       | 15%          |           1 |
| ftp75city2_f_pim_085 | pim     |         0 |         1 |           0.959 |             31 | map                  | B       | 15%          |           1 |
| ftp75city2_f_pim_090 | pim     |         0 |         1 |           0.955 |             35 | map                  | B       | 10%          |           1 |
| ftp75city2_f_pim_095 | pim     |         0 |         1 |           0.503 |             41 | map                  | B       | 5%           |           1 |
| ftp75city2_f_pim_105 | pim     |         0 |         1 |           0.118 |             40 | map                  | B       | 5%           |           0 |
| ftp75city2_f_pim_110 | pim     |         0 |         1 |           0.949 |             38 | map                  | B       | 10%          |           1 |
| ftp75city2_f_pim_115 | pim     |         0 |         1 |           0.958 |             32 | map                  | B       | 15%          |           1 |
| ftp75city2_f_waf_085 | waf     |         0 |         1 |           0.961 |             30 | maf                  | B       | 15%          |           1 |
| ftp75city2_f_waf_090 | waf     |         0 |         1 |           0.96  |             31 | maf                  | B       | 10%          |           1 |
| ftp75city2_f_waf_095 | waf     |         0 |         1 |           0.951 |             38 | maf                  | B       | 5%           |           1 |
| ftp75city2_f_waf_105 | waf     |         0 |         1 |           0.029 |            161 | maf                  | B       | 5%           |           0 |
| ftp75city2_f_waf_110 | waf     |         0 |         1 |           0.203 |             47 | maf                  | B       | 10%          |           1 |
| ftp75city2_f_waf_115 | waf     |         0 |         1 |           0.85  |             43 | maf                  | B       | 15%          |           1 |
| wltp_f_iml_4mm       | iml     |         0 |         1 |           0.665 |             33 | map                  | B       | leak 4 mm    |           1 |
| wltp_f_iml_6mm       | iml     |         0 |         1 |           0.809 |            138 | map                  | B       | leak 6 mm    |           1 |
| wltp_f_pic_085       | pic     |         0 |         1 |           0.92  |            144 | pic                  | B       | 15%          |           1 |
| wltp_f_pic_090       | pic     |         0 |         1 |           0.92  |             21 | pic                  | B       | 10%          |           1 |
| wltp_f_pic_095       | pic     |         0 |         1 |           0.866 |             19 | pic                  | B       | 5%           |           1 |
| wltp_f_pic_105       | pic     |         0 |         1 |           0.912 |             19 | map                  | B       | 5%           |           1 |
| wltp_f_pic_110       | pic     |         0 |         1 |           0.931 |             19 | map                  | B       | 10%          |           1 |
| wltp_f_pic_115       | pic     |         0 |         1 |           0.921 |            142 | map                  | B       | 15%          |           1 |
| wltp_f_pim_085       | pim     |         0 |         1 |           0.939 |             26 | map                  | B       | 15%          |           1 |
| wltp_f_pim_090       | pim     |         0 |         1 |           0.877 |            222 | map                  | B       | 10%          |           1 |
| wltp_f_pim_095       | pim     |         0 |         1 |           0.448 |             19 | map                  | B       | 5%           |           1 |
| wltp_f_pim_105       | pim     |         0 |         1 |           0.605 |             19 | map                  | B       | 5%           |           1 |
| wltp_f_pim_110       | pim     |         0 |         1 |           0.917 |            150 | map                  | B       | 10%          |           1 |
| wltp_f_pim_115       | pim     |         0 |         1 |           0.918 |            148 | map                  | B       | 15%          |           1 |
| wltp_f_waf_085       | waf     |         0 |         1 |           0.915 |             32 | maf                  | B       | 15%          |           1 |
| wltp_f_waf_090       | waf     |         0 |         1 |           0.863 |            151 | maf                  | B       | 10%          |           1 |
| wltp_f_waf_095       | waf     |         0 |         1 |           0.809 |             19 | maf                  | B       | 5%           |           1 |
| wltp_f_waf_105       | waf     |         0 |         1 |           0.045 |             19 | maf                  | B       | 5%           |           0 |
| wltp_f_waf_110       | waf     |         0 |         1 |           0.537 |            209 | maf                  | B       | 10%          |           1 |
| wltp_f_waf_115       | waf     |         0 |         1 |           0.831 |            150 | maf                  | B       | 15%          |           1 |
| wltp_NF              | healthy |         1 |         1 |           0.032 |            773 | maf                  | B       | healthy      |           0 |