平台内单 TXT 可见性分析
======================

入口：Performance_Analysis/access_report_pro.py（界面“可见性分析”按钮调用）。
本目录保留原 Access_single_txt 的选路、STK 采样和绘图实现。

输入：Output_Files/Access/Flying_Terminal/<终端>_individual_strand_access.txt。
输出：Output_Files/Access_Service_Path/。
  uplink_doppler_analysis.png：上行多普勒图。
  downlink_doppler_analysis.png：下行多普勒图。
  propagation_delay_analysis.png：单程时延图。
  data/BEST_service_path.csv：累计服务时间最长的路径。
  data/best_*.txt：原可见性报告副本。
  data/combined_per_second_results.csv：逐秒结果。
  data/access_summary.csv：采样摘要。
  data/pipeline_status.json：本次运行状态。

开始新分析时，上述两个输出目录会清空。界面“航线可见性结果展示”
只打开 Output_Files/Access/Flying_Terminal 中的 Individual Strand Access PNG。
横轴发射后秒数以当前 STK 场景开始时刻为零点。如该时刻并非实际发射时刻，
应在场景配置中校正后重新运行。
