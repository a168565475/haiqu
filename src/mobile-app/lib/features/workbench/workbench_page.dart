import 'dart:async';

import 'package:flutter/rendering.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../../app/feature_registry.dart';
import '../../app/routes.dart';
import '../../core/app_config.dart';
import '../../core/strings.dart';
import '../../design/components/components.dart';
import '../todo/todo_controller.dart';
import 'strings.dart';
import 'usage_store.dart';

const _oftenCount = 6;

class WorkbenchPage extends ConsumerStatefulWidget {
  const WorkbenchPage({super.key});

  @override
  ConsumerState<WorkbenchPage> createState() => _WorkbenchPageState();
}

class _WorkbenchPageState extends ConsumerState<WorkbenchPage> {
  final _scroll = ScrollController();
  final _anchors = <String, GlobalKey>{};
  String? _selected;
  bool _jumping = false;

  @override
  void initState() {
    super.initState();
    _scroll.addListener(_followScroll);
  }

  @override
  void dispose() {
    _scroll.dispose();
    super.dispose();
  }

  GlobalKey _anchor(String group) => _anchors.putIfAbsent(group, GlobalKey.new);

  /// 这一组的开头要滚到多少才在最上面。
  double? _offsetOf(String group) {
    final box = _anchors[group]?.currentContext?.findRenderObject();
    if (box == null) return null;
    return RenderAbstractViewport.of(box).getOffsetToReveal(box, 0).offset;
  }

  void _jumpTo(String group) {
    final offset = _offsetOf(group);
    if (offset == null) return;
    // 靠后的组滚不到最上面，选中哪个以点的为准。
    _jumping = true;
    _scroll.jumpTo(offset.clamp(0, _scroll.position.maxScrollExtent));
    _jumping = false;
    setState(() => _selected = group);
  }

  void _followScroll() {
    if (_jumping) return;
    // 开头已经滚过顶的组里，最靠下的那个。
    String? current;
    var nearest = double.negativeInfinity;
    for (final group in _anchors.keys) {
      final offset = _offsetOf(group);
      if (offset == null || offset > _scroll.offset + 1) continue;
      if (offset > nearest) (current, nearest) = (group, offset);
    }
    if (current != _selected) setState(() => _selected = current);
  }

  void _open(WorkbenchEntry entry) {
    unawaited(ref.read(usageProvider.notifier).record(entry.key));
    context.openEntry(entry.key);
  }

  /// 点得最多的几个。入口太少，或者一个都还没点过，就没有这一组。
  List<WorkbenchEntry> _often(List<WorkbenchGroup> groups) {
    final usage = ref.watch(usageProvider);
    final entries = [for (final group in groups) ...group.entries];
    if (entries.length < _oftenCount) return const [];
    final used = [
      for (final (index, entry) in entries.indexed)
        if (usage.containsKey(entry.key)) (index, entry),
    ];
    // 次数一样的，按原来的先后。
    used.sort((a, b) {
      final byCount = usage[b.$2.key]!.compareTo(usage[a.$2.key]!);
      return byCount != 0 ? byCount : a.$1.compareTo(b.$1);
    });
    return [for (final (_, entry) in used.take(_oftenCount)) entry];
  }

  @override
  Widget build(BuildContext context) {
    final registry = ref.watch(featureRegistryProvider);
    final config = ref.watch(appConfigProvider);
    final badges = ref.watch(todoProvider).value?.badges ?? const {};

    final known = [
      for (final group in config.value?.workbench ?? const <WorkbenchGroup>[])
        WorkbenchGroup(
          key: group.key,
          title: group.title,
          entries: [
            for (final entry in group.entries)
              if (registry.hasEntry(entry.key)) entry,
          ],
        ),
    ];
    final often = _often(known);
    final groups = [
      if (often.isNotEmpty)
        WorkbenchGroup(key: '', title: WorkbenchStrings.often, entries: often),
      for (final group in known)
        if (group.entries.isNotEmpty) group,
    ];

    final hasPerson = config.value?.hasPerson ?? false;
    final failed = config.hasError && !hasPerson;
    final selected = groups.indexWhere((group) => group.key == _selected);
    return AppPage(
      header: DarkHeader(
        title: WorkbenchStrings.title,
        plain: groups.isEmpty,
        child: groups.isEmpty
            ? null
            : GroupTabs(
                titles: [for (final group in groups) group.title],
                selected: selected < 0 ? 0 : selected,
                onTap: (index) => _jumpTo(groups[index].key),
              ),
      ),
      controller: _scroll,
      children: [
        if (groups.isNotEmpty)
          KeyGroups(
            children: [
              for (final group in groups)
                KeyGroup(
                  key: _anchor(group.key),
                  title: group.title,
                  children: [
                    for (final entry in group.entries)
                      KeyTile(
                        title: entry.title,
                        badge: badges[entry.key] ?? 0,
                        onTap: () => _open(entry),
                      ),
                  ],
                ),
            ],
          ),
        if (failed)
          EmptyState(
            CommonStrings.notConnected,
            actionLabel: CommonStrings.retry,
            onAction: ref.read(appConfigProvider.notifier).reload,
          )
        else if (groups.isEmpty && !config.isLoading)
          const EmptyState(WorkbenchStrings.nothing),
      ],
    );
  }
}
