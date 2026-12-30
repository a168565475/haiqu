import '../../app/feature_registry.dart';
import '../../design/icons.dart';
import 'chat_page.dart';
import 'strings.dart';

/// 助手：底部的一个标签，开通了的人才有。
final assistantModule = FeatureModule(
  id: 'assistant',
  tab: TabSpec(
    label: AssistantStrings.title,
    icon: AppIcons.chat,
    builder: (_) => const ChatPage(),
  ),
);
