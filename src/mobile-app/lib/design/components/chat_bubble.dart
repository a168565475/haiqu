import 'package:material_ui/material_ui.dart';

import '../theme.dart';
import 'label.dart';

/// `.me`：自己说的一句，靠右，最宽占七成八。
class ChatBubble extends StatelessWidget {
  const ChatBubble(this.text, {super.key});

  final String text;

  @override
  Widget build(BuildContext context) {
    final tokens = context.tokens;
    final round = Radius.circular(tokens.radius.bubble);
    return LayoutBuilder(
      builder: (_, space) => Align(
        alignment: Alignment.centerRight,
        heightFactor: 1,
        child: ConstrainedBox(
          constraints: BoxConstraints(maxWidth: space.maxWidth * 0.78),
          child: DecoratedBox(
            decoration: BoxDecoration(
              color: tokens.brand,
              borderRadius: BorderRadius.only(
                topLeft: round,
                topRight: round,
                bottomLeft: round,
                bottomRight: Radius.circular(tokens.radius.plate),
              ),
            ),
            child: Padding(
              padding: EdgeInsets.symmetric(
                horizontal: tokens.space.bubbleX,
                vertical: tokens.space.bubbleY,
              ),
              child: Label(
                text,
                style: tokens.text.bubble.copyWith(color: tokens.onBrand),
              ),
            ),
          ),
        ),
      ),
    );
  }
}

/// `.chat`：一句一句排下来，中间空一点。
class ChatList extends StatelessWidget {
  const ChatList({super.key, required this.children});

  final List<Widget> children;

  @override
  Widget build(BuildContext context) {
    final tokens = context.tokens;
    return Padding(
      padding: EdgeInsets.fromLTRB(
        tokens.space.chatX,
        tokens.space.chatTop,
        tokens.space.chatX,
        tokens.space.chatGap,
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        spacing: tokens.space.chatGap,
        children: children,
      ),
    );
  }
}
