/**
 * 全站状态颜色只有五种含义：
 * neutral 灰＝未开始或草稿；waiting 黄＝等人处理；active 蓝＝已确认或进行中；done 绿＝已完成；danger 红＝逾期或异常
 */
export type StatusTone = 'neutral' | 'waiting' | 'active' | 'done' | 'danger';
