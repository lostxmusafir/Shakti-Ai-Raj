"use client";

import { use } from "react";
import { Thread } from "@/components/chat/Thread";

export default function ChatPage({ params }: { params: Promise<{ chatId: string }> }) {
  const { chatId } = use(params);
  return <Thread key={chatId} chatId={chatId} />;
}
