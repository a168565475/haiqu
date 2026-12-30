/** 企业微信里已通过的报销、付款审批单 */
export interface ApprovalSlip {
  /** 审批编号 */
  id: string;
  type: string;
  applicant: string;
  department: string;
  reason: string;
  amount: string | null;
  submitted_at: number;
  passed_at: number | null;
  printed_at: string | null;
  printed_by: string;
}

export interface ApprovalPage {
  data: ApprovalSlip[];
  /** 空表示读完了 */
  next_cursor: string;
}
