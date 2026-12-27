import { theme as antdThemeApi } from 'antd'
import type { ThemeConfig } from 'antd'
import { brand } from '@/theme/brand'
import { palette, radii, typography } from '@/theme/tokens'

export type ThemeMode = 'light' | 'dark'

/**
 * Builds the Ant Design theme from brand + raw tokens so a single brand file
 * re-skins the whole UI. Kept as a factory (not a constant) so dark mode and
 * runtime brand switching stay possible.
 */
export function createAntdTheme(mode: ThemeMode = 'light'): ThemeConfig {
  const isDark = mode === 'dark'

  // #FFD400 is a light accent: it reads as a fill, border or tint, not as text
  // on a light surface and not behind a white glyph. Rules that put text *on*
  // the accent, or draw text *in* the accent, use one of these two instead of
  // `brand.primaryColor` so the UI stays legible.
  const primaryText = isDark ? brand.primaryTextDarkColor : brand.primaryTextColor
  const primaryTextHover = isDark ? brand.primaryTextDarkHoverColor : brand.primaryTextHoverColor
  const primaryTextActive = isDark
    ? brand.primaryTextDarkActiveColor
    : brand.primaryTextActiveColor
  const primaryTint = isDark ? palette.brandDark50 : palette.brand50
  const primaryTintHover = isDark ? palette.brandDark50Hover : palette.brand50Hover

  return {
    algorithm: isDark ? antdThemeApi.darkAlgorithm : antdThemeApi.defaultAlgorithm,
    token: {
      colorPrimary: brand.primaryColor,
      colorPrimaryHover: brand.primaryHoverColor,
      colorPrimaryActive: brand.primaryActiveColor,
      colorPrimaryText: primaryText,
      colorPrimaryTextHover: primaryTextHover,
      colorPrimaryTextActive: primaryTextActive,
      colorPrimaryBg: primaryTint,
      colorPrimaryBgHover: primaryTintHover,
      colorLink: primaryText,
      colorLinkHover: primaryTextHover,
      colorLinkActive: primaryTextActive,
      colorInfo: primaryText,
      colorSuccess: palette.success,
      colorWarning: palette.warning,
      colorError: palette.error,
      colorText: isDark ? palette.gray100 : palette.gray900,
      colorTextSecondary: isDark ? palette.gray400 : palette.gray500,
      colorBorder: isDark ? palette.darkBorder : palette.creamBorder,
      colorBorderSecondary: isDark ? palette.darkBorderSecondary : palette.creamBorderSecondary,
      colorBgLayout: isDark ? palette.darkCanvas : palette.canvas,
      colorBgContainer: isDark ? palette.darkSurface : palette.white,
      borderRadius: radii.md,
      borderRadiusLG: radii.lg,
      borderRadiusSM: radii.sm,
      controlHeight: 34,
      fontSize: typography.baseSize,
      fontFamily: typography.fontFamily,
      fontWeightStrong: typography.headingWeight,
      fontSizeHeading1: 26,
      fontSizeHeading2: 21,
      fontSizeHeading3: typography.size.pageTitle,
      fontSizeHeading4: typography.size.bodyStrong,
      fontSizeHeading5: typography.size.body,
      lineHeight: 1.45,
      wireframe: false,
    },
    components: {
      Layout: {
        headerBg: isDark ? palette.darkSurface : palette.white,
        headerHeight: 56,
        headerPadding: '0 20px',
        siderBg: isDark ? palette.darkSurface : palette.white,
        bodyBg: isDark ? palette.darkCanvas : palette.canvas,
      },
      Menu: {
        itemBg: 'transparent',
        subMenuItemBg: 'transparent',
        itemHoverBg: primaryTintHover,
        itemHoverColor: primaryTextHover,
        itemActiveBg: primaryTint,
        itemSelectedBg: primaryTint,
        itemSelectedColor: primaryText,
        itemBorderRadius: radii.md,
        itemHeight: 36,
        itemMarginInline: 10,
        iconSize: 16,
      },
      Button: {
        controlHeight: 34,
        borderRadius: radii.md,
        primaryColor: brand.onPrimaryColor,
        primaryShadow: 'none',
        defaultShadow: 'none',
        // Default (outlined) buttons: brand-coloured hover/active text and edge,
        // tinted fill. colorPrimaryHover is yellow and would be illegible as text.
        defaultHoverColor: primaryTextHover,
        defaultHoverBorderColor: brand.primaryHoverColor,
        defaultHoverBg: primaryTintHover,
        defaultActiveColor: primaryTextActive,
        defaultActiveBorderColor: brand.primaryActiveColor,
        defaultActiveBg: primaryTint,
        // Text buttons (sidebar actions, table row actions).
        textHoverBg: primaryTintHover,
        textTextHoverColor: primaryTextHover,
        textTextActiveColor: primaryTextActive,
      },
      Breadcrumb: {
        linkColor: primaryText,
        linkHoverColor: primaryTextHover,
      },
      Pagination: {
        itemActiveColor: primaryText,
        itemActiveColorHover: primaryTextHover,
      },
      Tabs: {
        itemSelectedColor: primaryText,
        itemHoverColor: primaryTextHover,
        itemActiveColor: primaryTextActive,
      },
      Table: {
        headerBg: isDark ? palette.darkTableHeader : palette.tableHeader,
        headerColor: isDark ? palette.gray400 : palette.gray500,
        headerSplitColor: 'transparent',
        headerBorderRadius: radii.sm,
        rowHoverBg: isDark ? palette.darkRowHover : palette.tableHover,
        cellPaddingBlock: 9,
        cellPaddingInline: 12,
        borderColor: isDark ? palette.darkBorderSecondary : palette.creamBorderSecondary,
      },
      Card: {
        bodyPadding: 20,
        headerFontSize: typography.size.bodyStrong,
      },
      Input: {
        controlHeight: 34,
        borderRadius: radii.md,
      },
      Select: {
        controlHeight: 34,
        borderRadius: radii.md,
      },
      Drawer: {
        paddingLG: 20,
      },
      Tag: {
        borderRadiusSM: 6,
      },
    },
  }
}

export const antdTheme = createAntdTheme('light')
