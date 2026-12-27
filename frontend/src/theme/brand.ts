/**
 * The only file a deployment needs to change to re-skin the product.
 * Everything else reads colours and naming from here (via `theme/`).
 */
export const brand = {
  appName: 'Next CRM',
  shortName: 'Next CRM',
  /** Brand accent (#FFD400 from the logo). Fills, borders and focus surfaces only. */
  primaryColor: '#FFD400',
  /** Hover fill for primary fills (buttons, badges). */
  primaryHoverColor: '#FFDF33',
  /** Pressed/active fill for primary fills. */
  primaryActiveColor: '#E6BE00',
  /** Accent for text on white/light surfaces: 6.1:1, passes WCAG AA. */
  primaryTextColor: '#7A5F00',
  /** Hover state for links and accent text on light surfaces: 7.4:1. */
  primaryTextHoverColor: '#6B5200',
  /** Active/pressed state for links and accent text on light surfaces: 9.6:1. */
  primaryTextActiveColor: '#574200',
  /** Accent for links and accent text on dark surfaces: 11.8:1 on the dark container. */
  primaryTextDarkColor: '#FFD400',
  /** Hover state for links and accent text on dark surfaces. */
  primaryTextDarkHoverColor: '#FFE14D',
  /** Active/pressed state for links and accent text on dark surfaces. */
  primaryTextDarkActiveColor: '#FFF0A3',
  /** Label colour for glyphs on a `primaryColor` fill: 13.6:1. */
  onPrimaryColor: '#0D0D0D',
  /** Full lockup for light surfaces (dark artwork). */
  logoUrl: '/nextcrm-logo-light.svg',
  /** Full lockup for dark surfaces (light artwork). */
  logoUrlDark: '/nextcrm-logo-dark.svg',
  /** Square mark used where the full lockup is too wide (collapsed sidebar, avatars). */
  logoMarkUrl: '/nextcrm-icon.svg',
  supportEmail: 'support@nextcrm.example',
  favicon: '/nextcrm-favicon.svg',
} as const

export type Brand = typeof brand
