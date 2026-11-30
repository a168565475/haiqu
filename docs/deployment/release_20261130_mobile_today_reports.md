# 手机主管今日报工查看与提交

正式版本 `20261130-mobile-today-reports`，运行源码 `8eaab9b16855f93aabf406f74bb3e8ac95ce7c47`，基线为 `20261130-desktop-login-origin`，服务器发布清单 SHA-256 `2aae29b8359e994a05b2673911d490bd2807ee44c82066d9b32556b8665df830`。

在[手机今日报工](https://erp.cnhitree.com/m/production-report?view=today)按日期、生产任务单核对员工提交的数量。相同产品、车间的明细归在一起，每行单列员工、工序和数量。主管核对后整单提交，在「已提交」中查看各产品、车间对应的正式报工编号。

三处手机源文件经过冻结、类型检查、生产构建及手机端 493 项测试。仅替换网页容器内的手机静态文件。校验了全部 656 个桌面文件，桌面同源入口仍为 `index-DoxSpj-W.js`。手机浏览器已发布入口、新报工组件与网页校验值一致，匿名报工查询受登录保护；没有代主管提交正式报工。原移动端员工身份、打卡和报工规则沿用上一版。

实际 backend、notification-worker、PostgreSQL、Redis、ClamAV 均沿用原容器，本次没有数据库迁移。运行清单及验收记录保存在 `/opt/haiqu-erp/deployment-logs/20261130-mobile-today-reports/`。
