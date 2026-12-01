/// <reference types="vite/client" />

interface ImportMetaEnv {
  readonly VITE_API_BASE_URL?: string;
  readonly VITE_OKP_TENANT_ID?: string;
  readonly VITE_OKP_SILO_ID?: string;
  // Add other VITE_ env vars as they appear in code.
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}
