import type { AppProps } from "next/app";
import "@fontsource-variable/inter/index.css";
import "../styles/globals.css";
import "../styles/workspace.css";
import "../styles/companies.css";
export default function App({ Component, pageProps }: AppProps) {
  return <Component {...pageProps} />;
}
