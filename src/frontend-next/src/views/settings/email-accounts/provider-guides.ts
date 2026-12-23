import type { EmailAccountInput } from '@/types/emailAccount';

export type EmailProviderKey =
  'qq' | 'netease163' | 'netease126' | 'gmail' | 'aliyun' | 'tencentBusiness' | 'outlook' | 'other';

export interface EmailProviderGuide {
  key: EmailProviderKey;
  label: string;
  supported: boolean;
  smtpHost?: string;
  smtpPort?: number;
  smtpSecurity?: EmailAccountInput['smtp_security'];
  authorizationName: string;
  steps: string[];
  notice?: string;
  helpUrl?: string;
  helpLabel?: string;
}

export const emailProviderGuides: EmailProviderGuide[] = [
  {
    key: 'qq',
    label: 'QQ 邮箱',
    supported: true,
    smtpHost: 'smtp.qq.com',
    smtpPort: 465,
    smtpSecurity: 'SSL',
    authorizationName: '授权码',
    steps: [
      '登录 QQ 邮箱网页版，进入“设置”，找到 POP3/IMAP/SMTP 等服务设置。',
      '开启 SMTP 服务，按页面提示完成身份验证并生成授权码。',
      '复制授权码填入本系统；SMTP 用户名填写完整 QQ 邮箱地址，不要填写 QQ 登录密码。'
    ],
    notice: '如果设置入口名称发生变化，可在 QQ 邮箱设置中搜索“SMTP”或“授权码”。',
    helpUrl: 'https://mail.qq.com/',
    helpLabel: '打开 QQ 邮箱'
  },
  {
    key: 'netease163',
    label: '网易 163',
    supported: true,
    smtpHost: 'smtp.163.com',
    smtpPort: 465,
    smtpSecurity: 'SSL',
    authorizationName: '客户端授权密码',
    steps: [
      '登录 163 邮箱网页版，进入“设置”，找到 POP3/SMTP/IMAP 客户端服务。',
      '开启 SMTP 服务，并按页面提示设置或生成客户端授权密码。',
      '本系统用户名填写完整 163 邮箱地址，授权码栏填写客户端授权密码，不要填写网页登录密码。'
    ],
    helpUrl: 'https://mail.163.com/',
    helpLabel: '打开 163 邮箱'
  },
  {
    key: 'netease126',
    label: '网易 126',
    supported: true,
    smtpHost: 'smtp.126.com',
    smtpPort: 465,
    smtpSecurity: 'SSL',
    authorizationName: '客户端授权密码',
    steps: [
      '登录 126 邮箱网页版，进入“设置”，找到 POP3/SMTP/IMAP 客户端服务。',
      '开启 SMTP 服务，并按页面提示设置或生成客户端授权密码。',
      '本系统用户名填写完整 126 邮箱地址，授权码栏填写客户端授权密码，不要填写网页登录密码。'
    ],
    helpUrl: 'https://mail.126.com/',
    helpLabel: '打开 126 邮箱'
  },
  {
    key: 'gmail',
    label: 'Gmail',
    supported: true,
    smtpHost: 'smtp.gmail.com',
    smtpPort: 465,
    smtpSecurity: 'SSL',
    authorizationName: '应用专用密码',
    steps: [
      '进入 Google 账号的“安全性”，先开启两步验证。',
      '在“应用专用密码”中创建一个用于 Haiqu ERP 的 16 位密码；若看不到该入口，请联系组织管理员确认策略。',
      '本系统用户名填写完整 Gmail 地址，授权码栏填写应用专用密码，不要填写 Google 账号密码。'
    ],
    notice: '修改 Google 账号密码后，原应用专用密码可能失效，需要重新生成并回到本系统更新。',
    helpUrl: 'https://myaccount.google.com/apppasswords',
    helpLabel: '打开 Google 应用专用密码'
  },
  {
    key: 'aliyun',
    label: '阿里企业邮箱',
    supported: true,
    smtpHost: 'smtp.qiye.aliyun.com',
    smtpPort: 465,
    smtpSecurity: 'SSL',
    authorizationName: '三方客户端安全密码',
    steps: [
      '请管理员确认当前账号允许使用第三方客户端和 SMTP 发信。',
      '登录阿里企业邮箱，在账号安全设置中生成“三方客户端安全密码”；若组织未启用该功能，则按管理员要求使用邮箱密码。',
      '本系统用户名填写完整企业邮箱地址，授权码栏优先填写三方客户端安全密码。'
    ],
    notice: '企业自定义 SMTP 域名可能不同；如管理员提供了专用服务器地址，请选择“其他邮箱”并按管理员参数填写。',
    helpUrl: 'https://help.aliyun.com/zh/document_detail/36576.html',
    helpLabel: '查看阿里邮箱官方说明'
  },
  {
    key: 'tencentBusiness',
    label: '腾讯企业邮箱',
    supported: true,
    smtpHost: 'smtp.exmail.qq.com',
    smtpPort: 465,
    smtpSecurity: 'SSL',
    authorizationName: '客户端授权码',
    steps: [
      '请管理员确认企业邮箱账号已允许使用第三方客户端。',
      '登录腾讯企业邮箱，在“设置”中找到客户端服务或安全登录设置，开启 SMTP 并获取客户端授权码。',
      '本系统用户名填写完整企业邮箱地址；开启安全登录后，授权码栏必须填写客户端授权码。'
    ],
    notice: '企业策略可能禁止员工自行开启客户端服务，找不到入口时请联系企业邮箱管理员。',
    helpUrl: 'https://exmail.qq.com/',
    helpLabel: '打开腾讯企业邮箱'
  },
  {
    key: 'outlook',
    label: 'Outlook / Microsoft 365',
    supported: false,
    smtpHost: 'smtp-mail.outlook.com',
    smtpPort: 587,
    smtpSecurity: 'STARTTLS',
    authorizationName: 'OAuth2 现代授权',
    steps: [
      'Outlook.com 官方要求使用 OAuth2（现代授权）。',
      '当前 Haiqu ERP 只支持 SMTP 用户名和授权码，尚未实现 Microsoft OAuth2 登录流程。',
      '请暂时改用其他受支持邮箱，或联系系统管理员评估增加 Microsoft OAuth2。'
    ],
    notice: '不要直接填写 Microsoft 账号密码；即使服务器和端口正确，认证仍可能失败。',
    helpUrl: 'https://support.microsoft.com/en-us/outlook/pop-imap-and-smtp-settings-for-outlook-com',
    helpLabel: '查看 Microsoft 官方说明'
  },
  {
    key: 'other',
    label: '其他邮箱',
    supported: true,
    authorizationName: '授权码或应用密码',
    steps: [
      '登录邮箱网页版，在设置中搜索“SMTP”“客户端服务”“第三方客户端”或“应用密码”。',
      '开启 SMTP，并记录服务商提供的服务器、端口、加密方式和授权码。',
      '若页面没有这些信息，请向企业邮箱管理员索取；不要根据邮箱域名猜测服务器地址。'
    ],
    notice: '本系统只支持 STARTTLS 和 SSL/TLS。若服务商只支持 OAuth2 或专用 API，当前无法接入。'
  }
];
