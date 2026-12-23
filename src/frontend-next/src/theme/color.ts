type Rgb = [number, number, number];

const WHITE: Rgb = [255, 255, 255];
const BLACK: Rgb = [0, 0, 0];
/** 与 tokens.css 深色下的面板底色一致 */
const DARK_SURFACE: Rgb = [28, 28, 31];
/** 正文大小的文字与底色至少要有的对比度 */
const MIN_CONTRAST = 4.5;

function parse(hex: string): Rgb {
  const value = Number.parseInt(hex.slice(1), 16);
  return [Math.floor(value / 65536) % 256, Math.floor(value / 256) % 256, value % 256];
}

const format = (rgb: Rgb) => `#${rgb.map(part => Math.round(part).toString(16).padStart(2, '0')).join('')}`;
const mix = (from: Rgb, to: Rgb, ratio: number) => from.map((part, i) => part + (to[i]! - part) * ratio) as Rgb;

function luminance(rgb: Rgb) {
  const [r, g, b] = rgb.map(part => {
    const value = part / 255;
    return value <= 0.04045 ? value / 12.92 : ((value + 0.055) / 1.055) ** 2.4;
  }) as Rgb;
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

export function contrast(a: string, b: string) {
  const [light, dark] = [luminance(parse(a)), luminance(parse(b))].sort((x, y) => y - x) as [number, number];
  return (light + 0.05) / (dark + 0.05);
}

/** 颜色太浅或太深时往 toward 方向调，直到在 background 上看得清 */
function readable(color: Rgb, background: Rgb, toward: Rgb): Rgb {
  for (let ratio = 0; ratio < 1; ratio += 0.05) {
    const candidate = mix(color, toward, ratio);
    if (contrast(format(candidate), format(background)) >= MIN_CONTRAST) return candidate;
  }
  return toward;
}

export const isHexColor = (value: string) => /^#[\da-f]{6}$/i.test(value);

/** ERP 配色的按钮颜色单独写在 tokens.css；换成别的主题色时跟着主题色走 */
const FLAT_BUTTONS = {
  '--erp-button-primary-solid': 'var(--erp-color-brand)',
  '--erp-button-primary-solid-hover': 'var(--erp-color-brand-hover)',
  '--erp-button-primary-pressed-background': 'var(--erp-color-brand-pressed)',
  '--erp-button-primary-disabled-surface': 'var(--erp-color-brand-light-5)',
  '--erp-button-plain-surface': 'var(--erp-color-selected)',
  '--erp-button-plain-border': 'var(--erp-color-brand-light-5)',
  '--erp-button-plain-text': 'var(--erp-color-selected-text)',
  '--erp-button-primary-surface': 'var(--erp-color-brand)',
  '--erp-button-primary-hover-surface': 'var(--erp-color-brand-hover)',
  '--erp-button-primary-border': 'var(--erp-color-brand)',
  '--erp-button-primary-shadow': 'none',
  '--erp-button-secondary-surface': 'var(--erp-color-surface)',
  '--erp-button-secondary-hover-surface': 'var(--erp-color-hover)',
  '--erp-button-secondary-border': 'var(--erp-color-control-border)',
  '--erp-button-secondary-shadow': 'none'
};

/** 由一个主题色算出按钮、选中、链接等一整组颜色，名称对应 tokens.css */
export function themeColorVars(color: string, dark: boolean): Record<string, string> {
  const brand = readable(parse(color), WHITE, BLACK);
  const surface = dark ? DARK_SURFACE : WHITE;
  const selected = mix(brand, surface, dark ? 0.72 : 0.9);
  const selectedText = readable(brand, selected, dark ? WHITE : BLACK);
  const vars: Record<string, Rgb> = {
    '--erp-color-brand': brand,
    '--erp-color-brand-hover': mix(brand, BLACK, 0.12),
    '--erp-color-brand-pressed': mix(brand, BLACK, 0.25),
    '--erp-color-brand-light-3': mix(brand, surface, 0.3),
    '--erp-color-brand-light-5': mix(brand, surface, 0.5),
    '--erp-color-brand-light-7': mix(brand, surface, 0.7),
    '--erp-color-brand-light-8': mix(brand, surface, 0.8),
    '--erp-color-focus': dark ? selectedText : brand,
    '--erp-color-hover': mix(brand, surface, dark ? 0.88 : 0.95),
    '--erp-color-selected': selected,
    '--erp-color-selected-text': selectedText,
    '--erp-logo-color': dark ? selectedText : brand,
    '--erp-color-info': selectedText,
    '--erp-color-info-soft': selected,
    '--erp-color-info-border': mix(brand, surface, dark ? 0.6 : 0.75)
  };
  return {
    ...Object.fromEntries(Object.entries(vars).map(([name, value]) => [name, format(value)])),
    ...FLAT_BUTTONS
  };
}

/** 左侧菜单单独选了底色时，这一栏里的文字、悬停和选中颜色；名称对应 tokens.css */
export function siderColorVars(siderColor: string, themeColor: string, logoColor = themeColor): Record<string, string> {
  const base = parse(siderColor);
  const brand = readable(parse(themeColor), WHITE, BLACK);
  const dark = contrast(siderColor, format(WHITE)) >= contrast(siderColor, format(BLACK));
  const strong = dark ? WHITE : BLACK;
  // 主题色和底色太接近时，选中项改用深浅区分，否则看不出选中了哪个
  const brandStandsOut = contrast(format(brand), siderColor) >= 1.5;
  const tint = brandStandsOut ? mix(brand, base, 0.85) : mix(base, WHITE, 0.45);
  const darkSelected = brandStandsOut ? brand : mix(base, BLACK, 0.35);
  const selected = dark ? darkSelected : tint;
  const vars: Record<string, Rgb> = {
    '--erp-color-surface': base,
    '--erp-color-neutral-hover': mix(base, strong, 0.1),
    '--erp-color-border-subtle': mix(base, strong, 0.12),
    '--erp-color-text-primary': readable(mix(strong, base, 0.1), base, strong),
    '--erp-color-text-regular': readable(mix(strong, base, 0.2), base, strong),
    '--erp-color-text-muted': readable(mix(strong, base, 0.4), base, strong),
    '--erp-color-text-disabled': mix(strong, base, 0.55),
    '--erp-color-selected': selected,
    '--erp-color-selected-text': dark ? WHITE : readable(brand, selected, BLACK),
    '--erp-logo-color': readable(parse(logoColor), base, strong)
  };
  return Object.fromEntries(Object.entries(vars).map(([name, value]) => [name, format(value)]));
}
