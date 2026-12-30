export type RobotFace = 'idle' | 'thinking' | 'answered' | 'unread' | 'offline';

export interface ErpDesktop {
  version: number;
  onNewVersion(callback: () => void): () => void;
  onHeartbeat?(callback: () => void): () => void;
  notify?(notice: { key: string; text: string }): void;
  onNoticeClick?(callback: (key: string) => void): () => void;
  setRobot?(state: { face: RobotFace; count: number } | null): void;
  onRobotClick?(callback: () => void): () => void;
}

export function desktop(): ErpDesktop | undefined {
  if (typeof window === 'undefined') return undefined;
  const api = (window as Window & { erpDesktop?: ErpDesktop }).erpDesktop;
  if (!api || !Number.isFinite(api.version) || api.version < 1) return undefined;
  // 第一步的顶栏直接登记新版提示。缺少这项能力时，仍给它一个可取消的空订阅。
  return typeof api.onNewVersion === 'function' ? api : { ...api, onNewVersion: () => () => {} };
}
