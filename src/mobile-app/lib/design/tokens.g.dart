// 由 tool/gen_tokens.dart 从 design/tokens.json 生成，不要手改。
// dart format off

import 'package:material_ui/material_ui.dart';

class AppTokens extends ThemeExtension<AppTokens> {
  const AppTokens({
    this.brand = const Color(0xFF16263A),
    this.accent = const Color(0xFF2A6CB8),
    this.tint = const Color(0xFFE6EFF9),
    this.ink = const Color(0xFF1B2430),
    this.paper = const Color(0xFFFFFFFF),
    this.floor = const Color(0xFFF3F5F7),
    this.line = const Color(0xFFDDE2E8),
    this.t2 = const Color(0xFF5B6778),
    this.t3 = const Color(0xFF9AA5B3),
    this.red = const Color(0xFFD7352E),
    this.green = const Color(0xFF12824A),
    this.tabIdle = const Color(0xFF8A94A2),
    this.chevron = const Color(0xFFB0B8C3),
    this.accentOff = const Color(0xFFC5D2E2),
    this.onBrand = const Color(0xFFFFFFFF),
    this.onBrandSoft = const Color(0x99FFFFFF),
    this.onBrandGo = const Color(0x80FFFFFF),
    this.onBrandZero = const Color(0x52FFFFFF),
    this.onBrandLine = const Color(0x24FFFFFF),
    this.track = const Color(0xFFE4E8ED),
    this.boxLine = const Color(0xFFCDD4DE),
    this.boxFocus = const Color(0xFFF2F7FD),
    this.boxBlank = const Color(0xFFB8C0CB),
    this.radio = const Color(0xFFC3CBD6),
    this.radioOff = const Color(0xFFE1E5EA),
    this.reject = const Color(0xFFEDF0F3),
    this.shade = const Color(0x750E1621),
    this.radius = const AppRadius(),
    this.space = const AppSpace(),
    this.size = const AppSize(),
    this.text = const AppText(),
  });

  final Color brand;
  final Color accent;
  final Color tint;
  final Color ink;
  final Color paper;
  final Color floor;
  final Color line;
  final Color t2;
  final Color t3;
  final Color red;
  final Color green;
  final Color tabIdle;
  final Color chevron;
  final Color accentOff;
  final Color onBrand;
  final Color onBrandSoft;
  final Color onBrandGo;
  final Color onBrandZero;
  final Color onBrandLine;
  final Color track;
  final Color boxLine;
  final Color boxFocus;
  final Color boxBlank;
  final Color radio;
  final Color radioOff;
  final Color reject;
  final Color shade;
  final AppRadius radius;
  final AppSpace space;
  final AppSize size;
  final AppText text;

  @override
  AppTokens copyWith({
    Color? brand,
    Color? accent,
    Color? tint,
    Color? ink,
    Color? paper,
    Color? floor,
    Color? line,
    Color? t2,
    Color? t3,
    Color? red,
    Color? green,
    Color? tabIdle,
    Color? chevron,
    Color? accentOff,
    Color? onBrand,
    Color? onBrandSoft,
    Color? onBrandGo,
    Color? onBrandZero,
    Color? onBrandLine,
    Color? track,
    Color? boxLine,
    Color? boxFocus,
    Color? boxBlank,
    Color? radio,
    Color? radioOff,
    Color? reject,
    Color? shade,
    AppRadius? radius,
    AppSpace? space,
    AppSize? size,
    AppText? text,
  }) => AppTokens(
    brand: brand ?? this.brand,
    accent: accent ?? this.accent,
    tint: tint ?? this.tint,
    ink: ink ?? this.ink,
    paper: paper ?? this.paper,
    floor: floor ?? this.floor,
    line: line ?? this.line,
    t2: t2 ?? this.t2,
    t3: t3 ?? this.t3,
    red: red ?? this.red,
    green: green ?? this.green,
    tabIdle: tabIdle ?? this.tabIdle,
    chevron: chevron ?? this.chevron,
    accentOff: accentOff ?? this.accentOff,
    onBrand: onBrand ?? this.onBrand,
    onBrandSoft: onBrandSoft ?? this.onBrandSoft,
    onBrandGo: onBrandGo ?? this.onBrandGo,
    onBrandZero: onBrandZero ?? this.onBrandZero,
    onBrandLine: onBrandLine ?? this.onBrandLine,
    track: track ?? this.track,
    boxLine: boxLine ?? this.boxLine,
    boxFocus: boxFocus ?? this.boxFocus,
    boxBlank: boxBlank ?? this.boxBlank,
    radio: radio ?? this.radio,
    radioOff: radioOff ?? this.radioOff,
    reject: reject ?? this.reject,
    shade: shade ?? this.shade,
    radius: radius ?? this.radius,
    space: space ?? this.space,
    size: size ?? this.size,
    text: text ?? this.text,
  );

  /// 只有一套样式，不做两套之间的渐变。
  @override
  AppTokens lerp(AppTokens? other, double t) => t < 0.5 ? this : other ?? this;
}

class AppRadius {
  const AppRadius();

  double get plate => 4;
  double get badge => 6;
  double get key => 10;
  double get card => 14;
  double get pill => 15;
  double get stop => 3;
  double get table => 12;
  double get chip => 16;
  double get suggestion => 17;
  double get bubble => 18;
  double get input => 22;
  double get dialog => 16;
  double get pickSheet => 18;
  double get sheet => 24;
}

class AppSpace {
  const AppSpace();

  double get page => 16;
  double get header => 20;
  double get section => 8;
  double get headerPlain => 18;
  double get headerWho => 22;
  double get boardTop => 10;
  double get boardBottom => 4;
  double get boardGo => 4;
  double get goInset => 5;
  double get sectionTop => 15;
  double get sectionBottom => 5;
  double get sectionCount => 6;
  double get row => 11;
  double get rowGap => 12;
  double get rowSub => 2;
  double get rowNumber => 8;
  double get sideNumber => 2;
  double get priceUnit => 3;
  double get plateX => 6;
  double get plateY => 2;
  double get tabTop => 6;
  double get tabText => 2;
  double get groupTab => 22;
  double get groupTabTop => 6;
  double get groupTop => 16;
  double get groupBottom => 8;
  double get keyLeft => 12;
  double get keyRight => 8;
  double get keyGap => 8;
  double get badgeX => 5;
  double get navLeft => 10;
  double get navGap => 4;
  double get kv => 13;
  double get kvGo => 2;
  double get action => 10;
  double get actionGap => 12;
  double get field => 16;
  double get fieldGap => 12;
  double get fieldErrorGap => 10;
  double get error => 2;
  double get sheetTop => 32;
  double get sheetX => 20;
  double get sheetTitle => 8;
  double get sheetButton => 20;
  double get brandLeft => 28;
  double get emptyTop => 76;
  double get emptyX => 24;
  double get emptyTitle => 18;
  double get buttonX => 26;
  double get craftTab => 26;
  double get craftTabTop => 8;
  double get craftTabCount => 5;
  double get chipBarTop => 10;
  double get chipBarBottom => 2;
  double get chipX => 14;
  double get chipGap => 8;
  double get nameSoft => 6;
  double get ticketTop => 13;
  double get ticketBottom => 14;
  double get ticketGap => 12;
  double get ticketMeta => 5;
  double get ticketMetaGap => 8;
  double get ticketBar => 11;
  double get craftTop => 14;
  double get craftBottom => 6;
  double get heroTop => 4;
  double get heroBottom => 16;
  double get heroSoft => 8;
  double get heroMeta => 4;
  double get heroEnds => 18;
  double get heroBar => 10;
  double get heroShort => 8;
  double get heroShortNumber => 4;
  double get rowSubNumber => 6;
  double get titleTop => 14;
  double get titleBottom => 12;
  double get titleNumber => 2;
  double get titleNote => 6;
  double get quantity => 9;
  double get quantityGap => 10;
  double get quantityNote => 1;
  double get quantityNoteNumber => 3;
  double get quantityX => 12;
  double get quantityHeadTop => 13;
  double get quantityHeadBottom => 1;
  double get quantityUnderHead => 6;
  double get sum => 16;
  double get note => 8;
  double get searchLeft => 12;
  double get searchRight => 10;
  double get pickTop => 20;
  double get pickTitle => 6;
  double get pickBottom => 6;
  double get pickNumber => 8;
  double get writeX => 12;
  double get writeY => 10;
  double get writeBottom => 14;
  double get writeButton => 6;
  double get doneTop => 24;
  double get doneBottom => 18;
  double get doneNumber => 8;
  double get doneUnit => 6;
  double get doneName => 30;
  double get headerIcon => 14;
  double get chatTop => 12;
  double get chatX => 14;
  double get chatGap => 10;
  double get bubbleX => 14;
  double get bubbleY => 9;
  double get answerX => 4;
  double get answerBlock => 6;
  double get answerMark => 8;
  double get answerTerm => 12;
  double get goLeft => 14;
  double get goRight => 8;
  double get goY => 10;
  double get goArrow => 4;
  double get goNumber => 10;
  double get goAside => 16;
  double get suggestionX => 14;
  double get suggestionY => 7;
  double get suggestionEdge => 2;
  double get inputX => 12;
  double get inputTop => 8;
  double get inputBottom => 9;
  double get inputTextX => 16;
  double get inputTextY => 10;
  double get dialogEdge => 28;
  double get dialogTop => 22;
  double get dialogX => 20;
  double get dialogBottom => 16;
  double get dialogText => 8;
  double get dialogNumber => 2;
  double get dialogButtons => 18;
  double get dialogButtonGap => 10;
}

class AppSize {
  const AppSize();

  double get hairline => 0.5;
  double get boardLine => 1;
  double get badLine => 1.5;
  double get tabMark => 3;
  double get icon => 24;
  double get iconBack => 28;
  double get iconGo => 18;
  double get bar => 46;
  double get tabBar => 59;
  double get tabPillWidth => 58;
  double get tabPillHeight => 30;
  double get board => 58;
  double get groupTabs => 40;
  double get key => 54;
  double get badge => 22;
  double get field => 54;
  double get fieldLabel => 66;
  double get button => 52;
  double get sheetButton => 54;
  double get smallButton => 46;
  double get sheet => 392;
  double get brandTop => 214;
  double get brandArea => 452;
  double get craftTabs => 42;
  double get chip => 32;
  double get ticketMeta => 20;
  double get ticketBar => 4;
  double get heroBar => 8;
  double get tableHead => 30;
  double get tableLine => 48;
  double get tableLineTwo => 58;
  double get tableNumber => 68;
  double get quantityWidth => 108;
  double get quantityHeight => 46;
  double get focusLine => 2;
  double get quantityCursor => 26;
  double get write => 96;
  double get search => 38;
  double get searchCursor => 21;
  double get iconClear => 20;
  double get answerTerm => 35;
  double get answerCell => 220;
  double get send => 44;
  double get iconSend => 22;
  double get stop => 14;
  double get radio => 22;
  double get radioLine => 2;
  double get radioOn => 7;
}

class AppText {
  const AppText();

  TextStyle get title => const TextStyle(fontSize: 26, height: 37 / 26, fontWeight: FontWeight.w600, leadingDistribution: TextLeadingDistribution.even, letterSpacing: 0.5);
  TextStyle get who => const TextStyle(fontSize: 26, height: 46 / 26, fontWeight: FontWeight.w600, leadingDistribution: TextLeadingDistribution.even, letterSpacing: 0);
  TextStyle get whoRoles => const TextStyle(fontSize: 14, height: 21.5 / 14, fontWeight: FontWeight.w400, leadingDistribution: TextLeadingDistribution.even, letterSpacing: 0);
  TextStyle get navTitle => const TextStyle(fontSize: 20, height: 28 / 20, fontWeight: FontWeight.w600, leadingDistribution: TextLeadingDistribution.even, letterSpacing: 0);
  TextStyle get sub => const TextStyle(fontSize: 14, height: 20 / 14, fontWeight: FontWeight.w400, leadingDistribution: TextLeadingDistribution.even, letterSpacing: 0);
  TextStyle get board => const TextStyle(fontSize: 17, height: 24 / 17, fontWeight: FontWeight.w600, leadingDistribution: TextLeadingDistribution.even, letterSpacing: 0);
  TextStyle get boardNumber => const TextStyle(fontSize: 42, height: 42 / 42, fontWeight: FontWeight.w600, leadingDistribution: TextLeadingDistribution.even, letterSpacing: 0, fontFamily: 'BarlowSC', fontFeatures: [FontFeature.tabularFigures()]);
  TextStyle get section => const TextStyle(fontSize: 15, height: 21 / 15, fontWeight: FontWeight.w600, leadingDistribution: TextLeadingDistribution.even, letterSpacing: 0);
  TextStyle get sectionNumber => const TextStyle(fontSize: 16, height: 19 / 16, fontWeight: FontWeight.w500, leadingDistribution: TextLeadingDistribution.even, letterSpacing: 0, fontFamily: 'BarlowSC', fontFeatures: [FontFeature.tabularFigures()]);
  TextStyle get row => const TextStyle(fontSize: 17, height: 24 / 17, fontWeight: FontWeight.w500, leadingDistribution: TextLeadingDistribution.even, letterSpacing: 0);
  TextStyle get rowSub => const TextStyle(fontSize: 13, height: 19 / 13, fontWeight: FontWeight.w400, leadingDistribution: TextLeadingDistribution.even, letterSpacing: 0);
  TextStyle get rowNumber => const TextStyle(fontSize: 14.5, height: 19 / 14.5, fontWeight: FontWeight.w500, leadingDistribution: TextLeadingDistribution.even, letterSpacing: 0.3, fontFamily: 'BarlowSC', fontFeatures: [FontFeature.tabularFigures()]);
  TextStyle get side => const TextStyle(fontSize: 14, height: 20 / 14, fontWeight: FontWeight.w400, leadingDistribution: TextLeadingDistribution.even, letterSpacing: 0);
  TextStyle get sideNumber => const TextStyle(fontSize: 15.5, height: 20 / 15.5, fontWeight: FontWeight.w500, leadingDistribution: TextLeadingDistribution.even, letterSpacing: 0, fontFamily: 'BarlowSC', fontFeatures: [FontFeature.tabularFigures()]);
  TextStyle get price => const TextStyle(fontSize: 22, height: 26 / 22, fontWeight: FontWeight.w500, leadingDistribution: TextLeadingDistribution.even, letterSpacing: 0, fontFamily: 'BarlowSC', fontFeatures: [FontFeature.tabularFigures()]);
  TextStyle get plate => const TextStyle(fontSize: 12, height: 16 / 12, fontWeight: FontWeight.w600, leadingDistribution: TextLeadingDistribution.even, letterSpacing: 0);
  TextStyle get tab => const TextStyle(fontSize: 11, height: 15 / 11, fontWeight: FontWeight.w500, leadingDistribution: TextLeadingDistribution.even, letterSpacing: 0);
  TextStyle get tabOn => const TextStyle(fontSize: 11, height: 15 / 11, fontWeight: FontWeight.w600, leadingDistribution: TextLeadingDistribution.even, letterSpacing: 0);
  TextStyle get groupTab => const TextStyle(fontSize: 16, height: 22 / 16, fontWeight: FontWeight.w400, leadingDistribution: TextLeadingDistribution.even, letterSpacing: 0);
  TextStyle get groupTabOn => const TextStyle(fontSize: 16, height: 22 / 16, fontWeight: FontWeight.w600, leadingDistribution: TextLeadingDistribution.even, letterSpacing: 0);
  TextStyle get key => const TextStyle(fontSize: 15, height: 21 / 15, fontWeight: FontWeight.w500, leadingDistribution: TextLeadingDistribution.even, letterSpacing: 0);
  TextStyle get badge => const TextStyle(fontSize: 15, height: 22 / 15, fontWeight: FontWeight.w600, leadingDistribution: TextLeadingDistribution.even, letterSpacing: 0, fontFamily: 'BarlowSC');
  TextStyle get kv => const TextStyle(fontSize: 17, height: 24 / 17, fontWeight: FontWeight.w400, leadingDistribution: TextLeadingDistribution.even, letterSpacing: 0);
  TextStyle get kvStrong => const TextStyle(fontSize: 17, height: 24 / 17, fontWeight: FontWeight.w500, leadingDistribution: TextLeadingDistribution.even, letterSpacing: 0);
  TextStyle get kvNumber => const TextStyle(fontSize: 19, height: 24 / 19, fontWeight: FontWeight.w500, leadingDistribution: TextLeadingDistribution.even, letterSpacing: 0.3, fontFamily: 'BarlowSC', fontFeatures: [FontFeature.tabularFigures()]);
  TextStyle get secret => const TextStyle(fontSize: 20, height: 24 / 20, fontWeight: FontWeight.w400, leadingDistribution: TextLeadingDistribution.even, letterSpacing: 5);
  TextStyle get fieldLabel => const TextStyle(fontSize: 16, height: 22 / 16, fontWeight: FontWeight.w400, leadingDistribution: TextLeadingDistribution.even, letterSpacing: 0);
  TextStyle get fieldNumber => const TextStyle(fontSize: 21, height: 26 / 21, fontWeight: FontWeight.w500, leadingDistribution: TextLeadingDistribution.even, letterSpacing: 0.6, fontFamily: 'BarlowSC', fontFeatures: [FontFeature.tabularFigures()]);
  TextStyle get error => const TextStyle(fontSize: 14, height: 20 / 14, fontWeight: FontWeight.w400, leadingDistribution: TextLeadingDistribution.even, letterSpacing: 0);
  TextStyle get button => const TextStyle(fontSize: 17, height: 24 / 17, fontWeight: FontWeight.w600, leadingDistribution: TextLeadingDistribution.even, letterSpacing: 0);
  TextStyle get smallButton => const TextStyle(fontSize: 16, height: 22 / 16, fontWeight: FontWeight.w600, leadingDistribution: TextLeadingDistribution.even, letterSpacing: 0);
  TextStyle get empty => const TextStyle(fontSize: 16, height: 22 / 16, fontWeight: FontWeight.w400, leadingDistribution: TextLeadingDistribution.even, letterSpacing: 0);
  TextStyle get emptyTitle => const TextStyle(fontSize: 18, height: 25 / 18, fontWeight: FontWeight.w600, leadingDistribution: TextLeadingDistribution.even, letterSpacing: 0);
  TextStyle get brand => const TextStyle(fontSize: 54, height: 76 / 54, fontWeight: FontWeight.w600, leadingDistribution: TextLeadingDistribution.even, letterSpacing: 6);
  TextStyle get sheetTitle => const TextStyle(fontSize: 22, height: 31 / 22, fontWeight: FontWeight.w600, leadingDistribution: TextLeadingDistribution.even, letterSpacing: 0);
  TextStyle get caption => const TextStyle(fontSize: 13, height: 18 / 13, fontWeight: FontWeight.w400, leadingDistribution: TextLeadingDistribution.even, letterSpacing: 0);
  TextStyle get chip => const TextStyle(fontSize: 14, height: 20 / 14, fontWeight: FontWeight.w500, leadingDistribution: TextLeadingDistribution.even, letterSpacing: 0);
  TextStyle get chipOn => const TextStyle(fontSize: 14, height: 20 / 14, fontWeight: FontWeight.w600, leadingDistribution: TextLeadingDistribution.even, letterSpacing: 0);
  TextStyle get ticket => const TextStyle(fontSize: 18, height: 25 / 18, fontWeight: FontWeight.w600, leadingDistribution: TextLeadingDistribution.even, letterSpacing: 0);
  TextStyle get ticketNumber => const TextStyle(fontSize: 32, height: 27 / 32, fontWeight: FontWeight.w600, leadingDistribution: TextLeadingDistribution.even, letterSpacing: 0, fontFamily: 'BarlowSC', fontFeatures: [FontFeature.tabularFigures()]);
  TextStyle get taskNumber => const TextStyle(fontSize: 15.5, height: 19 / 15.5, fontWeight: FontWeight.w500, leadingDistribution: TextLeadingDistribution.even, letterSpacing: 0.3, fontFamily: 'BarlowSC', fontFeatures: [FontFeature.tabularFigures()]);
  TextStyle get hero => const TextStyle(fontSize: 24, height: 34 / 24, fontWeight: FontWeight.w600, leadingDistribution: TextLeadingDistribution.even, letterSpacing: 0);
  TextStyle get heroNumber => const TextStyle(fontSize: 42, height: 40 / 42, fontWeight: FontWeight.w600, leadingDistribution: TextLeadingDistribution.even, letterSpacing: 0, fontFamily: 'BarlowSC', fontFeatures: [FontFeature.tabularFigures()]);
  TextStyle get short => const TextStyle(fontSize: 15, height: 21 / 15, fontWeight: FontWeight.w600, leadingDistribution: TextLeadingDistribution.even, letterSpacing: 0);
  TextStyle get tableNumber => const TextStyle(fontSize: 21, height: 26 / 21, fontWeight: FontWeight.w600, leadingDistribution: TextLeadingDistribution.even, letterSpacing: 0, fontFamily: 'BarlowSC', fontFeatures: [FontFeature.tabularFigures()]);
  TextStyle get tableSub => const TextStyle(fontSize: 13, height: 17 / 13, fontWeight: FontWeight.w400, leadingDistribution: TextLeadingDistribution.even, letterSpacing: 0);
  TextStyle get name => const TextStyle(fontSize: 20, height: 28 / 20, fontWeight: FontWeight.w600, leadingDistribution: TextLeadingDistribution.even, letterSpacing: 0);
  TextStyle get link => const TextStyle(fontSize: 15, height: 21 / 15, fontWeight: FontWeight.w500, leadingDistribution: TextLeadingDistribution.even, letterSpacing: 0);
  TextStyle get limitNumber => const TextStyle(fontSize: 14.5, height: 19 / 14.5, fontWeight: FontWeight.w500, leadingDistribution: TextLeadingDistribution.even, letterSpacing: 0, fontFamily: 'BarlowSC', fontFeatures: [FontFeature.tabularFigures()]);
  TextStyle get quantity => const TextStyle(fontSize: 27, height: 32 / 27, fontWeight: FontWeight.w600, leadingDistribution: TextLeadingDistribution.even, letterSpacing: 0, fontFamily: 'BarlowSC', fontFeatures: [FontFeature.tabularFigures()]);
  TextStyle get quantityHead => const TextStyle(fontSize: 14, height: 20 / 14, fontWeight: FontWeight.w600, leadingDistribution: TextLeadingDistribution.even, letterSpacing: 0);
  TextStyle get sum => const TextStyle(fontSize: 13, height: 16 / 13, fontWeight: FontWeight.w400, leadingDistribution: TextLeadingDistribution.even, letterSpacing: 0);
  TextStyle get sumNumber => const TextStyle(fontSize: 32, height: 30 / 32, fontWeight: FontWeight.w600, leadingDistribution: TextLeadingDistribution.even, letterSpacing: 0, fontFamily: 'BarlowSC', fontFeatures: [FontFeature.tabularFigures()]);
  TextStyle get note => const TextStyle(fontSize: 14, height: 20 / 14, fontWeight: FontWeight.w500, leadingDistribution: TextLeadingDistribution.even, letterSpacing: 0);
  TextStyle get search => const TextStyle(fontSize: 20, height: 24 / 20, fontWeight: FontWeight.w500, leadingDistribution: TextLeadingDistribution.even, letterSpacing: 0.4, fontFamily: 'BarlowSC', fontFeatures: [FontFeature.tabularFigures()]);
  TextStyle get pickTitle => const TextStyle(fontSize: 18, height: 25 / 18, fontWeight: FontWeight.w600, leadingDistribution: TextLeadingDistribution.even, letterSpacing: 0);
  TextStyle get pick => const TextStyle(fontSize: 17, height: 24 / 17, fontWeight: FontWeight.w600, leadingDistribution: TextLeadingDistribution.even, letterSpacing: 0);
  TextStyle get pickNumber => const TextStyle(fontSize: 26, height: 26 / 26, fontWeight: FontWeight.w600, leadingDistribution: TextLeadingDistribution.even, letterSpacing: 0, fontFamily: 'BarlowSC', fontFeatures: [FontFeature.tabularFigures()]);
  TextStyle get pickUnit => const TextStyle(fontSize: 13, height: 15 / 13, fontWeight: FontWeight.w400, leadingDistribution: TextLeadingDistribution.even, letterSpacing: 0);
  TextStyle get done => const TextStyle(fontSize: 17, height: 24 / 17, fontWeight: FontWeight.w600, leadingDistribution: TextLeadingDistribution.even, letterSpacing: 0);
  TextStyle get doneNumber => const TextStyle(fontSize: 80, height: 72 / 80, fontWeight: FontWeight.w600, leadingDistribution: TextLeadingDistribution.even, letterSpacing: 0, fontFamily: 'BarlowSC', fontFeatures: [FontFeature.tabularFigures()]);
  TextStyle get bubble => const TextStyle(fontSize: 16, height: 23 / 16, fontWeight: FontWeight.w400, leadingDistribution: TextLeadingDistribution.even, letterSpacing: 0);
  TextStyle get answer => const TextStyle(fontSize: 16, height: 25 / 16, fontWeight: FontWeight.w400, leadingDistribution: TextLeadingDistribution.even, letterSpacing: 0);
  TextStyle get go => const TextStyle(fontSize: 15, height: 21 / 15, fontWeight: FontWeight.w600, leadingDistribution: TextLeadingDistribution.even, letterSpacing: 0);
  TextStyle get goOff => const TextStyle(fontSize: 15, height: 21 / 15, fontWeight: FontWeight.w500, leadingDistribution: TextLeadingDistribution.even, letterSpacing: 0);
  TextStyle get goNumber => const TextStyle(fontSize: 16.5, height: 21 / 16.5, fontWeight: FontWeight.w600, leadingDistribution: TextLeadingDistribution.even, letterSpacing: 0.3, fontFamily: 'BarlowSC', fontFeatures: [FontFeature.tabularFigures()]);
  TextStyle get wait => const TextStyle(fontSize: 15, height: 21 / 15, fontWeight: FontWeight.w400, leadingDistribution: TextLeadingDistribution.even, letterSpacing: 0);
  TextStyle get cellCode => const TextStyle(fontSize: 16, height: 24 / 16, fontWeight: FontWeight.w600, leadingDistribution: TextLeadingDistribution.even, letterSpacing: 0.3, fontFamily: 'BarlowSC', fontFeatures: [FontFeature.tabularFigures()]);
  TextStyle get cellNumber => const TextStyle(fontSize: 19, height: 24 / 19, fontWeight: FontWeight.w600, leadingDistribution: TextLeadingDistribution.even, letterSpacing: 0, fontFamily: 'BarlowSC', fontFeatures: [FontFeature.tabularFigures()]);
  TextStyle get dialogTitle => const TextStyle(fontSize: 19, height: 27 / 19, fontWeight: FontWeight.w600, leadingDistribution: TextLeadingDistribution.even, letterSpacing: 0);
  TextStyle get dialogText => const TextStyle(fontSize: 16, height: 24 / 16, fontWeight: FontWeight.w400, leadingDistribution: TextLeadingDistribution.even, letterSpacing: 0);
  TextStyle get dialogNumber => const TextStyle(fontSize: 18, height: 24 / 18, fontWeight: FontWeight.w500, leadingDistribution: TextLeadingDistribution.even, letterSpacing: 0, fontFamily: 'BarlowSC', fontFeatures: [FontFeature.tabularFigures()]);
}
