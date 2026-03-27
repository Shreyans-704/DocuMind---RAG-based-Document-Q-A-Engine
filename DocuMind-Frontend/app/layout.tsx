import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
title: "DocuMind - AI-Powered Document Q&A",
description:
"Chat with your documents using AI. Upload PDFs and get instant answers powered by advanced AI.",
};

export default function RootLayout({
children,
}: {
children: React.ReactNode;
}) {
return ( <html lang="en" className="h-full antialiased"> <body className="min-h-full flex flex-col">{children}</body> </html>
);
}
