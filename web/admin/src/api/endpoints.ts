// Wire paths are centralized so deployed clients can retain their legacy aliases.
export const endpoints = {
  customizations: "/api/admin/v1/diary-customizations/",
  billing: "/api/admin/v1/billing/",
  fonts: "/api/admin/v1/fonts/",
  materials: "/api/admin/v1/materials/",
  print: "/api/admin/v1/print/",
  presets: "/api/admin/v1/diary-presets/",
  invitations: "/api/admin/v1/experience/invitations/",
  production: "/api/admin/v1/ai-production/",
  sync: "/api/admin/v1/content-sync/",
} as const;
