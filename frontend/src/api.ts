import type { Booking, ChatAttachmentReply, ChatReply, OCRResult, PassengerInput, SavedPassenger, SpeechTranscript } from "./types";

const API_URL = import.meta.env.VITE_API_URL ?? "http://localhost:8000/api/v1";

async function request<T>(path: string, options: RequestInit = {}, token?: string): Promise<T> {
  const headers = new Headers(options.headers);
  if (!(options.body instanceof FormData)) headers.set("Content-Type", "application/json");
  if (token) headers.set("Authorization", `Bearer ${token}`);
  const response = await fetch(`${API_URL}${path}`, {
    ...options,
    headers,
  });
  if (!response.ok) {
    const error = await response.json().catch(() => ({ detail: "خطای ناشناخته" }));
    throw new Error(error.error?.message ?? error.detail ?? "درخواست ناموفق بود");
  }
  return response.json() as Promise<T>;
}

export const api = {
  requestOtp: (phone: string) => request<{ message: string; test_code?: string }>("/auth/request-otp", { method: "POST", body: JSON.stringify({ phone }) }),
  verifyOtp: (phone: string, code: string) => request<{ token: string }>("/auth/verify-otp", { method: "POST", body: JSON.stringify({ phone, code }) }),
  startChat: (token: string) => request<{ id: number; reply: string; speech_provider?: string }>("/chat/conversations", { method: "POST" }, token),
  sendMessage: (token: string, id: number, text: string, references?: { reference_flight_id?: number; reference_return_flight_id?: number; reference_hotel_id?: number }) =>
    request<ChatReply>(`/chat/conversations/${id}/messages`, { method: "POST", body: JSON.stringify({ text, ...references }) }, token),
  sendAttachment: (token: string, id: number, file: File) => {
    const body = new FormData();
    body.append("file", file);
    return request<ChatAttachmentReply>(`/chat/conversations/${id}/attachments`, { method: "POST", body }, token);
  },
  listPassengers: (token: string) => request<SavedPassenger[]>("/passengers", {}, token),
  createPassenger: (token: string, passenger: PassengerInput) => request<SavedPassenger>("/passengers", { method: "POST", body: JSON.stringify(passenger) }, token),
  extractDocument: (token: string, documentType: PassengerInput["document_type"], file: File) => {
    const body = new FormData();
    body.append("document_type", documentType);
    body.append("file", file);
    return request<OCRResult>("/ocr/extract", { method: "POST", body }, token);
  },
  transcribeSpeech: (token: string, audio: Blob, signal: AbortSignal, acknowledgedProvider: string) => {
    const body = new FormData();
    const extension = audio.type.includes("mp4") ? "m4a"
      : audio.type.includes("ogg") ? "ogg"
        : audio.type.includes("wav") ? "wav"
          : "webm";
    body.append("language", "fa-IR");
    body.append("acknowledged_provider", acknowledgedProvider);
    body.append("file", audio, `voice.${extension}`);
    return request<SpeechTranscript>("/speech/transcribe", { method: "POST", body, signal }, token);
  },
  createBooking: (token: string, payload: object) => request<Booking>("/bookings", { method: "POST", body: JSON.stringify(payload) }, token),
  pay: (token: string, bookingId: number, idempotencyKey: string) => request<Booking>(`/bookings/${bookingId}/pay`, { method: "POST", body: JSON.stringify({ idempotency_key: idempotencyKey }) }, token),
};
