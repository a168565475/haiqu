abstract final class MeStrings {
  static const title = '我的';
  static const changePassword = '改密码';
  static const version = '版本';
  static const signOut = '退出登录';
  static const currentPassword = '现在的密码';
  static const newPassword = '新密码';
  static const again = '再输一次';
  static const save = '保存';

  static String roles(List<String> titles) => titles.join('、');
}
