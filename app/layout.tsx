import type { Metadata, Viewport } from "next";
import { Inter, Sora } from "next/font/google";
import "./globals.css";

const inter = Inter({
  subsets: ["latin"],
  variable: "--font-sans",
  display: "swap"
});

const sora = Sora({
  subsets: ["latin"],
  variable: "--font-display",
  display: "swap"
});

const siteUrl = "https://streammind.vercel.app";

export const metadata: Metadata = {
  metadataBase: new URL(siteUrl),
  title: {
    default: "StreamMind Ultra — Real-Time AI Recommendations at Scale",
    template: "%s · StreamMind Ultra"
  },
  description:
    "A production-grade recommendation engine inspired by Netflix and YouTube. Two-stage retrieval, real-time Kafka feature pipelines, FAISS vector search, and full MLOps — serving personalized picks in milliseconds.",
  keywords: [
    "recommendation system",
    "machine learning",
    "MLOps",
    "two-tower model",
    "FAISS",
    "Kafka",
    "real-time ML",
    "feature store",
    "StreamMind"
  ],
  authors: [{ name: "StreamMind Ultra" }],
  openGraph: {
    title: "StreamMind Ultra — Real-Time AI Recommendations at Scale",
    description:
      "Two-stage retrieval, real-time feature pipelines, and vector search — a Netflix-grade recommender with full MLOps instrumentation.",
    url: siteUrl,
    siteName: "StreamMind Ultra",
    type: "website"
  },
  twitter: {
    card: "summary_large_image",
    title: "StreamMind Ultra — Real-Time AI Recommendations at Scale",
    description:
      "A Netflix-grade recommendation engine with two-stage retrieval, real-time pipelines, and full MLOps."
  }
};

export const viewport: Viewport = {
  themeColor: "#08050a"
};

export default function RootLayout({
  children
}: {
  children: React.ReactNode;
}) {
  return (
    <html lang="en" className={`${inter.variable} ${sora.variable}`}>
      <body className="font-sans antialiased">
        <div className="noise" aria-hidden />
        {children}
      </body>
    </html>
  );
}
