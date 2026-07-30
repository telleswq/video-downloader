import type { Metadata, Viewport } from "next";
import { Inter } from "next/font/google";
import "./globals.css";

const inter = Inter({
  variable: "--font-inter",
  subsets: ["latin"],
  display: "swap",
});

const SITE_URL = process.env.NEXT_PUBLIC_SITE_URL ?? "http://localhost:3000";

export const metadata: Metadata = {
  metadataBase: new URL(SITE_URL),
  title: {
    default: "Wise Downloader — Baixe vídeos e áudios do YouTube",
    template: "%s · Wise Downloader",
  },
  description:
    "Baixe vídeos do YouTube em MP4, MP3 ou ambos os formatos, com acompanhamento de progresso em tempo real.",
  applicationName: "Wise Downloader",
  openGraph: {
    type: "website",
    locale: "pt_BR",
    siteName: "Wise Downloader",
    title: "Wise Downloader — Baixe vídeos e áudios do YouTube",
    description:
      "Baixe vídeos do YouTube em MP4, MP3 ou ambos os formatos, com acompanhamento de progresso em tempo real.",
  },
  twitter: {
    card: "summary",
    title: "Wise Downloader — Baixe vídeos e áudios do YouTube",
    description:
      "Baixe vídeos do YouTube em MP4, MP3 ou ambos os formatos, com acompanhamento de progresso em tempo real.",
  },
  robots: {
    index: true,
    follow: true,
  },
};

export const viewport: Viewport = {
  width: "device-width",
  initialScale: 1,
  themeColor: [
    { media: "(prefers-color-scheme: light)", color: "#f7f7f5" },
    { media: "(prefers-color-scheme: dark)", color: "#111312" },
  ],
};

/**
 * Aplica o tema salvo (ou a preferência do sistema) antes da primeira
 * pintura, evitando o "flash" de tema errado. Script estático, sem dados
 * de usuário — seguro para dangerouslySetInnerHTML.
 */
const THEME_INIT_SCRIPT = `
(function () {
  try {
    var tema = localStorage.getItem("tema");
    var escuro = tema ? tema === "escuro" : window.matchMedia("(prefers-color-scheme: dark)").matches;
    document.documentElement.classList.toggle("dark", escuro);
  } catch (erro) {}
})();
`;

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="pt-BR" className={`${inter.variable} h-full antialiased`} suppressHydrationWarning>
      <head>
        <script dangerouslySetInnerHTML={{ __html: THEME_INIT_SCRIPT }} />
      </head>
      {/*
        suppressHydrationWarning no body: extensoes de navegador (ColorZilla,
        gestores de senha, tradutores) injetam atributos como
        cz-shortcut-listen no <body> antes do React hidratar. O React acusa
        divergencia servidor/cliente por algo que nao veio do nosso codigo e
        que nao podemos controlar. Suprimir aqui evita que esse ruido esconda
        um erro de hidratacao de verdade.
      */}
      <body
        className="min-h-full flex flex-col font-sans"
        suppressHydrationWarning
      >
        {children}
      </body>
    </html>
  );
}
