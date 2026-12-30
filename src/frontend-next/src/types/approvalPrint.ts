/** 企业微信里的报销、付款、零星采购、采购、借款审批单 */
export interface ApprovalSlip {
  /** 审批编号 */
  id: string;
  type: string;
  applicant: string;
  department: string;
  reason: string;
  amount: string | null;
  /** 附件个数，含审批意见和备注里的 */
  attachments: number;
  submitted_at: number;
  /** 审批中、已通过、已驳回、已撤销…… */
  status: string;
  /** 已通过的才能打印 */
  printable: boolean;
  passed_at: number | null;
  printed_at: string | null;
  printed_by: string;
}
