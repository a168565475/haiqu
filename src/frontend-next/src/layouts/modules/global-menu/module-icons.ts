import type { Component } from 'vue';
import {
  Box,
  DataBoard,
  Document,
  Goods,
  House,
  Money,
  Odometer,
  Promotion,
  SetUp,
  Setting,
  Shop,
  ShoppingCart,
  User,
  UserFilled
} from '@element-plus/icons-vue';

const moduleIcons: Record<string, Component> = {
  workbench: Odometer,
  'outreach-management': Promotion,
  'customer-management': User,
  'sample-management': Goods,
  'product-management': Box,
  'production-management': Document,
  'procurement-management': ShoppingCart,
  'business-purchasing-management': Shop,
  'workshop-management': SetUp,
  'warehouse-management': House,
  'finance-management': Money,
  'employee-management': UserFilled,
  boards: DataBoard,
  settings: Setting
};

export function moduleIcon(key: string): Component {
  return moduleIcons[key] ?? Document;
}
