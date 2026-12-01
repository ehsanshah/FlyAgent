import { FormEvent, useEffect, useRef, useState } from "react";
import {
  ArrowRight,
  Bot,
  Check,
  CreditCard,
  FileScan,
  Home,
  Luggage,
  Mic,
  Paperclip,
  Plane,
  Search,
  Send,
  Sparkles,
  Square,
  UserRound,
  X,
} from "lucide-react";
import { api } from "./api";
import type { BookedFlight, Booking, Flight, Hotel, PassengerInput, SavedPassenger } from "./types";
import { createVoiceMeter } from "./voice-meter";

type Screen = "login" | "home" | "chat" | "passenger" | "passengerDetails" | "invoice" | "success";
type Message = {
  id: string;
  role: "user" | "assistant";
  text: string;
  attachmentName?: string;
  flights?: Flight[];
  returnFlights?: Flight[];
  roundTrip?: boolean;
  hotels?: Hotel[];
  inventoryAdmin?: boolean;
  missingField?: string | null;
};
type PassengerDraft = PassengerInput & {
  birth_date_display: string;
  mode: "manual" | "saved";
  savedPassengerId?: number;
  savePassenger: boolean;
  ocrExtracted: boolean;
  ocrConfirmed: boolean;
  ocrSimulated: boolean;
  ocrWarning?: string;
  uploading: boolean;
};

type SpeechResultEvent = {
  resultIndex: number;
  results: ArrayLike<{
    isFinal: boolean;
    0: { transcript: string };
  }>;
};
type SpeechErrorEvent = { error: string };
type BrowserSpeechRecognition = {
  lang: string;
  continuous: boolean;
  interimResults: boolean;
  maxAlternatives: number;
  onstart: (() => void) | null;
  onsoundstart: (() => void) | null;
  onsoundend: (() => void) | null;
  onresult: ((event: SpeechResultEvent) => void) | null;
  onerror: ((event: SpeechErrorEvent) => void) | null;
  onend: (() => void) | null;
  start: () => void;
  stop: () => void;
  abort: () => void;
};
type SpeechRecognitionConstructor = new () => BrowserSpeechRecognition;
type VoiceState = "idle" | "requesting" | "recording" | "processing" | "cancelled" | "error";
type TripSelection = {
  flight?: Flight;
  returnFlight?: Flight;
  hotel?: Hotel;
};
const VOICE_RECORDING_STATUS = "در حال ضبط… برای پایان و ارسال دوباره روی میکروفن بزنید.";
const VOICE_PROCESSING_STATUS = "در حال تبدیل صدا به متن برای ارسال…";
const VOICE_WAVEFORM_BARS = 24;
const getSpeechRecognition = () => {
  const speechWindow = window as typeof window & {
    SpeechRecognition?: SpeechRecognitionConstructor;
    webkitSpeechRecognition?: SpeechRecognitionConstructor;
  };
  return speechWindow.SpeechRecognition ?? speechWindow.webkitSpeechRecognition;
};
const canRecordMicrophone = () => typeof MediaRecorder === "function"
  && typeof navigator.mediaDevices?.getUserMedia === "function";
const getRecordingMimeType = () => {
  if (typeof MediaRecorder.isTypeSupported !== "function") return "";
  return [
    "audio/mp4",
    "audio/webm;codecs=opus",
    "audio/ogg;codecs=opus",
    "audio/webm",
  ].find((mimeType) => MediaRecorder.isTypeSupported(mimeType)) ?? "";
};

const money = (value: number) => `${new Intl.NumberFormat("fa-IR").format(value)} ریال`;
const compatibleReturn = (outbound: Flight, inbound: Flight) =>
  outbound.origin === inbound.destination && outbound.destination === inbound.origin &&
  (inbound.departure_date > outbound.departure_date ||
    (inbound.departure_date === outbound.departure_date && inbound.departure_time > outbound.departure_time));

const soleOption = <T,>(options: T[]) => options.length === 1 ? options[0] : undefined;

function FlightResults({ title, options, disabled, locked, selected, isCompatible, onSelect }: {
  title: string;
  options: Flight[];
  disabled: boolean;
  locked: boolean;
  selected?: Flight;
  isCompatible: (flight: Flight) => boolean;
  onSelect: (flight: Flight) => void;
}) {
  if (!options.length) return null;
  const count = new Intl.NumberFormat("fa-IR");
  return <div className="results">
    <h3>{title} ({count.format(options.length)})</h3>
    {options.map((flight) => <button
      type="button" key={flight.id} disabled={disabled || locked || !isCompatible(flight)}
      className={`result-card ${disabled ? "inventory-view" : ""} ${selected?.id === flight.id ? "selected" : ""}`}
      aria-pressed={selected?.id === flight.id} onClick={() => onSelect(flight)}
    >
      <span><strong>{flight.airline}</strong><small>{flight.origin} ← {flight.destination} · {persianDate(flight.departure_date)} · {flight.departure_time}</small><small>{flight.flight_number} · {flight.aircraft_model}</small><small>فقط {count.format(Math.min(flight.capacity, 8))} صندلی باقی مانده</small></span>
      <b>{money(flight.price_irr)}</b>
    </button>)}
  </div>;
}

function InvoiceFlight({ title, flight, total }: { title: string; flight?: BookedFlight; total: number }) {
  return <div className="invoice-line">
    <div className="invoice-detail">
      <span>{title}</span>
      {flight && <>
        <strong>{flight.airline} <bdi>{flight.flight_number}</bdi></strong>
        <small>{flight.origin} به {flight.destination} · {persianDate(flight.departure_date)} · ساعت <bdi>{toPersianDigits(flight.departure_time)}</bdi></small>
      </>}
    </div>
    <b>{flight || total > 0 ? money(total) : "انتخاب نشده"}</b>
  </div>;
}
const createClientId = () => {
  if (typeof globalThis.crypto?.randomUUID === "function") {
    return globalThis.crypto.randomUUID();
  }

  if (typeof globalThis.crypto?.getRandomValues === "function") {
    const bytes = globalThis.crypto.getRandomValues(new Uint8Array(16));
    bytes[6] = (bytes[6] & 0x0f) | 0x40;
    bytes[8] = (bytes[8] & 0x3f) | 0x80;
    const hex = Array.from(bytes, (byte) => byte.toString(16).padStart(2, "0")).join("");
    return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`;
  }

  return `${Date.now().toString(36)}-${Math.random().toString(36).slice(2)}`;
};
const normalizeDigits = (value: string) => value.replace(/[۰-۹٠-٩]/g, (digit) => {
  const persianIndex = "۰۱۲۳۴۵۶۷۸۹".indexOf(digit);
  return String(persianIndex >= 0 ? persianIndex : "٠١٢٣٤٥٦٧٨٩".indexOf(digit));
});
const toPersianDigits = (value: string) => value.replace(/\d/g, (digit) => "۰۱۲۳۴۵۶۷۸۹"[Number(digit)]);
const JALALI_MONTHS = [
  "فروردین", "اردیبهشت", "خرداد", "تیر", "مرداد", "شهریور",
  "مهر", "آبان", "آذر", "دی", "بهمن", "اسفند",
];
const currentJalaliYear = Number(new Intl.DateTimeFormat("en-US-u-ca-persian", {
  year: "numeric",
}).formatToParts(new Date()).find((item) => item.type === "year")?.value ?? "1405");
const jalaliBirthYears = Array.from({ length: 121 }, (_, index) => currentJalaliYear - index);
const jalaliDateParts = (value: string) => {
  const [year = "", month = "", day = ""] = normalizeDigits(value).split("/");
  return { year, month, day };
};
const jalaliMonthDays = (month: string) => {
  const numericMonth = Number(month);
  if (!numericMonth) return 31;
  if (numericMonth >= 1 && numericMonth <= 6) return 31;
  return 30;
};
const persianNumericDate = (isoDate: string) => {
  const parts = new Intl.DateTimeFormat("en-US-u-ca-persian", {
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).formatToParts(new Date(`${isoDate}T12:00:00`));
  const part = (type: string) => parts.find((item) => item.type === type)?.value ?? "";
  return toPersianDigits(`${part("year")}/${part("month")}/${part("day")}`);
};
const jalaliDateToIso = (input: string) => {
  const normalized = normalizeDigits(input.trim()).replace(/[.-]/g, "/");
  const match = normalized.match(/^(\d{4})\/(\d{1,2})\/(\d{1,2})$/);
  if (!match) return "";
  const year = Number(match[1]);
  const month = Number(match[2]);
  const day = Number(match[3]);
  if (year < 1200 || year > 1600 || month < 1 || month > 12 || day < 1 || day > 31) return "";

  const adjustedYear = year + 1595;
  let days = -355668
    + 365 * adjustedYear
    + Math.floor(adjustedYear / 33) * 8
    + Math.floor(((adjustedYear % 33) + 3) / 4)
    + day;
  days += month < 7 ? (month - 1) * 31 : (month - 7) * 30 + 186;
  let gregorianYear = 400 * Math.floor(days / 146097);
  days %= 146097;
  if (days > 36524) {
    days -= 1;
    gregorianYear += 100 * Math.floor(days / 36524);
    days %= 36524;
    if (days >= 365) days += 1;
  }
  gregorianYear += 4 * Math.floor(days / 1461);
  days %= 1461;
  if (days > 365) {
    gregorianYear += Math.floor((days - 1) / 365);
    days = (days - 1) % 365;
  }
  let gregorianDay = days + 1;
  const leap = gregorianYear % 4 === 0 && (gregorianYear % 100 !== 0 || gregorianYear % 400 === 0);
  const monthLengths = [0, 31, leap ? 29 : 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31];
  let gregorianMonth = 1;
  while (gregorianMonth <= 12 && gregorianDay > monthLengths[gregorianMonth]) {
    gregorianDay -= monthLengths[gregorianMonth];
    gregorianMonth += 1;
  }
  const isoDate = `${gregorianYear}-${String(gregorianMonth).padStart(2, "0")}-${String(gregorianDay).padStart(2, "0")}`;
  const expected = `${year}/${String(month).padStart(2, "0")}/${String(day).padStart(2, "0")}`;
  return normalizeDigits(persianNumericDate(isoDate)) === expected ? isoDate : "";
};
const persianDate = (isoDate: string) => {
  const [year, month, day] = isoDate.split("-").map(Number);
  return new Intl.DateTimeFormat("fa-IR-u-ca-persian", {
    year: "numeric",
    month: "long",
    day: "numeric",
  }).format(new Date(year, month - 1, day));
};
const isoDateAfter = (days: number) => {
  const value = new Date();
  value.setDate(value.getDate() + days);
  return value.toISOString().slice(0, 10);
};
const emptyPassenger = (): PassengerDraft => ({
  mode: "manual",
  first_name: "",
  last_name: "",
  document_type: "national_id",
  document_number: "",
  birth_date: "",
  birth_date_display: "",
  savePassenger: false,
  ocrExtracted: false,
  ocrConfirmed: false,
  ocrSimulated: false,
  uploading: false,
});
const passengerIsComplete = (passenger: PassengerDraft) => (
  passenger.mode === "saved"
    ? Boolean(passenger.savedPassengerId)
    : Boolean(
      passenger.first_name.trim()
      && passenger.last_name.trim()
      && passenger.document_number.trim()
      && passenger.birth_date,
    )
);
const travelServices = [
  { icon: "✈️", label: "پرواز", badge: "جدید" },
  { icon: "🏨", label: "هتل" },
  { icon: "🚆", label: "قطار" },
  { icon: "🚌", label: "اتوبوس" },
  { icon: "🏡", label: "ویلا و اقامتگاه" },
  { icon: "🛂", label: "ویزا" },
  { icon: "🧳", label: "تور" },
  { icon: "🚘", label: "شوفر", badge: "ویژه" },
  { icon: "📱", label: "eSIM" },
  { icon: "☂️", label: "بیمه مسافرتی" },
  { icon: "💺", label: "CIP فرودگاهی" },
  { icon: "🌍", label: "کی‌کجا" },
  { icon: "🗂️", label: "پیگیری خرید" },
  { icon: "💳", label: "سفر کارت" },
  { icon: "💎", label: "باشگاه مشتریان" },
  { icon: "🎧", label: "پشتیبانی" },
];

export function App() {
  const [screen, setScreen] = useState<Screen>("login");
  const [phone, setPhone] = useState("09120000000");
  const [otp, setOtp] = useState("123456");
  const [token, setToken] = useState("");
  const [conversationId, setConversationId] = useState<number>();
  const [speechProvider, setSpeechProvider] = useState("faster_whisper");
  const [input, setInput] = useState("");
  const [messages, setMessages] = useState<Message[]>([]);
  const quickReplyPending = useRef(false);
  const chatInputRef = useRef<HTMLInputElement>(null);
  const [activeResultsMessageId, setActiveResultsMessageId] = useState<string>();
  const [flights, setFlights] = useState<Flight[]>([]);
  const [returnFlights, setReturnFlights] = useState<Flight[]>([]);
  const [hotels, setHotels] = useState<Hotel[]>([]);
  const [inventoryAdminView, setInventoryAdminView] = useState(false);
  const [selectedFlight, setSelectedFlight] = useState<Flight>();
  const [selectedReturnFlight, setSelectedReturnFlight] = useState<Flight>();
  const [selectedHotel, setSelectedHotel] = useState<Hotel>();
  const [collected, setCollected] = useState<Record<string, string | number | boolean | null>>({});
  const [booking, setBooking] = useState<Booking>();
  const [savedPassengers, setSavedPassengers] = useState<SavedPassenger[]>([]);
  const [passengerDrafts, setPassengerDrafts] = useState<PassengerDraft[]>([]);
  const [editingPassengerIndex, setEditingPassengerIndex] = useState(0);
  const [attachment, setAttachment] = useState<File>();
  const [chatLimitedUntil, setChatLimitedUntil] = useState(0);
  const [clockMs, setClockMs] = useState(Date.now());
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const [voiceState, setVoiceState] = useState<VoiceState>("idle");
  const [voiceStatus, setVoiceStatus] = useState("");
  const [nativeSoundDetected, setNativeSoundDetected] = useState(false);
  const waveformRef = useRef<HTMLDivElement | null>(null);
  const voiceMeterRef = useRef<ReturnType<typeof createVoiceMeter>>(undefined);
  const recognitionRef = useRef<BrowserSpeechRecognition | null>(null);
  const mediaRecorderRef = useRef<MediaRecorder | null>(null);
  const mediaStreamRef = useRef<MediaStream | null>(null);
  const voiceOperationRef = useRef(0);
  const voiceTimeoutRef = useRef<number | undefined>(undefined);
  const transcriptionAbortRef = useRef<AbortController | null>(null);
  const demoPrompt = `پرواز و هتل از تهران به کیش ${persianDate(isoDateAfter(7))} تا ${persianDate(isoDateAfter(10))} برای ۱ نفر`;
  const travelerCount = Math.max(1, Number(collected.travelers ?? 1));
  const requestedServiceType = collected.service_type;
  const roundTrip = collected.round_trip === true;
  const selectedTrip = { flight: selectedFlight, returnFlight: selectedReturnFlight, hotel: selectedHotel };
  const selectionsComplete = isCompleteTrip(selectedTrip);
  const selectionLabel = roundTrip
    ? (selectedHotel ? "پرواز رفت‌وبرگشت و هتل" : "پرواز رفت‌وبرگشت")
    : selectedFlight && selectedHotel
    ? "پرواز و هتل"
    : selectedFlight
      ? "فقط پرواز"
      : "فقط هتل";
  const chatLimitSeconds = Math.max(0, Math.ceil((chatLimitedUntil - clockMs) / 1000));
  const chatIsLimited = chatLimitSeconds > 0;
  const chatLimitMinutes = Math.max(1, Math.ceil(chatLimitSeconds / 60));
  const voiceListening = voiceState === "requesting" || voiceState === "recording";
  const voiceBusy = voiceListening || voiceState === "processing";
  const selectionLocked = voiceBusy || loading || chatIsLimited;
  const showOpenAIVoiceNotice = speechProvider === "openai" && canRecordMicrophone() && !chatIsLimited;

  function isCompleteTrip({ flight, returnFlight, hotel }: TripSelection) {
    if (!activeResultsMessageId || inventoryAdminView) return false;
    const flightsComplete = Boolean(flight && (!roundTrip || (
      returnFlight && compatibleReturn(flight, returnFlight)
    )));
    if (requestedServiceType === "flight") return flightsComplete;
    if (requestedServiceType === "hotel") return Boolean(hotel);
    if (requestedServiceType === "bundle") return flightsComplete && Boolean(hotel);
    return false;
  }

  function getConfirmedTrip(): TripSelection | undefined {
    if (selectionsComplete) return selectedTrip;
    if (!activeResultsMessageId || inventoryAdminView) return undefined;
    const hotel = selectedHotel ?? soleOption(hotels);
    const outboundOptions = selectedFlight ? [selectedFlight] : flights;
    const inboundOptions = selectedReturnFlight ? [selectedReturnFlight] : returnFlights;
    const flightPair = roundTrip ? soleOption(outboundOptions.flatMap((flight) =>
      inboundOptions.filter((inbound) => compatibleReturn(flight, inbound))
        .map((returnFlight) => ({ flight, returnFlight })),
    )) : { flight: soleOption(outboundOptions) };
    const trip = { ...flightPair, hotel };
    return isCompleteTrip(trip) ? trip : undefined;
  }

  useEffect(() => {
    if (!chatIsLimited) return undefined;
    const timer = window.setInterval(() => setClockMs(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, [chatIsLimited]);

  useEffect(() => () => cancelVoiceInput(true), []);

  useEffect(() => {
    if (screen === "chat" && !chatIsLimited) return;
    cancelVoiceInput(true);
  }, [screen, chatIsLimited]);

  async function login(event: FormEvent) {
    event.preventDefault();
    setError("");
    setLoading(true);
    try {
      await api.requestOtp(phone);
      const result = await api.verifyOtp(phone, otp);
      setToken(result.token);
      setScreen("home");
    } catch (err) {
      setError(err instanceof Error ? err.message : "ورود ناموفق بود");
    } finally {
      setLoading(false);
    }
  }

  async function openChat() {
    if (conversationId && messages.length > 0) {
      setScreen("chat");
      return;
    }
    setLoading(true);
    try {
      const result = await api.startChat(token);
      setConversationId(result.id);
      setSpeechProvider(result.speech_provider ?? "faster_whisper");
      setMessages([{ id: createClientId(), role: "assistant", text: result.reply }]);
      setActiveResultsMessageId(undefined);
      setFlights([]);
      setReturnFlights([]);
      setHotels([]);
      setSelectedFlight(undefined);
      setSelectedReturnFlight(undefined);
      setSelectedHotel(undefined);
      setInventoryAdminView(false);
      setScreen("chat");
    } finally {
      setLoading(false);
    }
  }

  function send(event: FormEvent) {
    event.preventDefault();
    if (chatIsLimited || loading || voiceBusy || (!input.trim() && !attachment) || !conversationId) return;
    const selectedAttachment = attachment;
    setInput("");
    setAttachment(undefined);
    setVoiceState("idle");
    setVoiceStatus("");
    void sendChatMessage(conversationId, input.trim(), selectedAttachment);
  }

  async function sendChatMessage(chatId: number, text: string, selectedAttachment?: File) {
    setError("");
    setMessages((current) => [...current, {
      id: createClientId(),
      role: "user",
      text: text || "فایل پیوست شد",
      attachmentName: selectedAttachment?.name,
    }]);
    setLoading(true);
    try {
      let attachmentLimited = false;
      if (selectedAttachment) {
        const attached = await api.sendAttachment(token, chatId, selectedAttachment);
        if (attached.limited && attached.retry_after_seconds) {
          const now = Date.now();
          setClockMs(now);
          setChatLimitedUntil(now + attached.retry_after_seconds * 1000);
          attachmentLimited = true;
        }
        setMessages((current) => [...current, { id: createClientId(), role: "assistant", text: attached.reply }]);
      }
      if (text && !attachmentLimited) {
        const result = await api.sendMessage(token, chatId, text, inventoryAdminView ? undefined : {
          reference_flight_id: selectedFlight?.id ?? flights[0]?.id,
          reference_return_flight_id: selectedReturnFlight?.id ?? returnFlights[0]?.id,
          reference_hotel_id: selectedHotel?.id ?? hotels[0]?.id,
        });
        if (result.limited && result.retry_after_seconds) {
          const now = Date.now();
          setClockMs(now);
          setChatLimitedUntil(now + result.retry_after_seconds * 1000);
        }
        if (result.confirm_selection && !result.limited) {
          const trip = getConfirmedTrip();
          const reply = trip
            ? "انتخاب تأیید شد. بریم سراغ انتخاب مسافران."
            : activeResultsMessageId && !inventoryAdminView
              ? "اول گزینه‌های موردنظرتان را از کارت‌ها انتخاب کنید. بعد بگویید «تأیید هست»."
              : "گزینه‌ای برای تأیید نمایش داده نشده. بگویید چه پرواز یا هتلی می‌خواهید.";
          setMessages((current) => [...current, { id: createClientId(), role: "assistant", text: reply }]);
          if (trip) await openPassengerStep(trip);
          return;
        }
        const responseMessageId = createClientId();
        const refined = result.refined_service;
        const responseFlights = refined && refined !== "flight" ? flights : result.flights;
        const responseReturnFlights = refined && refined !== "return_flight" ? returnFlights : (result.return_flights ?? []);
        const responseHotels = refined && refined !== "hotel" ? hotels : result.hotels;
        setMessages((current) => [...current, {
          id: responseMessageId,
          role: "assistant",
          text: result.reply,
          missingField: result.missing_field,
          flights: responseFlights,
          returnFlights: responseReturnFlights,
          roundTrip: result.collected.round_trip === true,
          hotels: responseHotels,
          inventoryAdmin: result.inventory_admin,
        }]);
        if (result.preserve_results) return;
        setActiveResultsMessageId(
          responseFlights.length > 0 || responseReturnFlights.length > 0 || responseHotels.length > 0
            ? responseMessageId
            : undefined,
        );
        setFlights(responseFlights);
        setReturnFlights(responseReturnFlights);
        setHotels(responseHotels);
        setInventoryAdminView(result.inventory_admin);
        if (!refined || refined === "flight") setSelectedFlight(undefined);
        if (!refined || refined === "return_flight") setSelectedReturnFlight(undefined);
        if (!refined || refined === "hotel") setSelectedHotel(undefined);
        setCollected(result.collected);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "ارسال پیام ناموفق بود");
    } finally {
      setLoading(false);
    }
  }

  function clearVoiceTimeout() {
    if (voiceTimeoutRef.current !== undefined) {
      window.clearTimeout(voiceTimeoutRef.current);
      voiceTimeoutRef.current = undefined;
    }
  }

  async function chooseTravelerCount(count: number) {
    if (!conversationId || selectionLocked || quickReplyPending.current) return;
    quickReplyPending.current = true;
    try {
      await sendChatMessage(conversationId, `${toPersianDigits(String(count))} نفر`);
    } finally {
      quickReplyPending.current = false;
    }
  }

  function stopMediaStream() {
    stopVoiceMeter();
    mediaStreamRef.current?.getTracks().forEach((track) => track.stop());
    mediaStreamRef.current = null;
  }

  function stopVoiceMeter() {
    voiceMeterRef.current?.stop();
    voiceMeterRef.current = undefined;
  }

  function setVoiceFailure(message: string) {
    cancelVoiceInput(true);
    setVoiceState("error");
    setVoiceStatus(message);
  }

  function cancelVoiceInput(silent = false) {
    voiceOperationRef.current += 1;
    clearVoiceTimeout();
    transcriptionAbortRef.current?.abort();
    transcriptionAbortRef.current = null;
    recognitionRef.current?.abort();
    recognitionRef.current = null;
    const recorder = mediaRecorderRef.current;
    mediaRecorderRef.current = null;
    if (recorder && recorder.state !== "inactive") recorder.stop();
    stopMediaStream();
    setVoiceState(silent ? "idle" : "cancelled");
    setVoiceStatus(silent ? "" : "ضبط لغو شد.");
  }

  function sendVoiceTranscript(operation: number, chatId: number, transcript: string) {
    if (operation !== voiceOperationRef.current) return;
    const text = transcript.trim();
    if (!text) {
      setVoiceFailure("گفتاری تشخیص داده نشد. دوباره تلاش کنید.");
      return;
    }
    voiceOperationRef.current += 1;
    setVoiceState("idle");
    setVoiceStatus("");
    void sendChatMessage(chatId, text);
  }

  function stopVoiceInput() {
    clearVoiceTimeout();
    stopVoiceMeter();
    setVoiceState("processing");
    setVoiceStatus(VOICE_PROCESSING_STATUS);
    try {
      if (recognitionRef.current) recognitionRef.current.stop();
      else if (mediaRecorderRef.current?.state === "recording") mediaRecorderRef.current.stop();
    } catch {
      setVoiceFailure("پایان ضبط صدا ناموفق بود. دوباره تلاش کنید.");
    }
  }

  function startNativeRecognition(Recognition: SpeechRecognitionConstructor, operation: number, chatId: number) {
    const recognition = new Recognition();
    recognitionRef.current = recognition;
    recognition.lang = "fa-IR";
    recognition.continuous = false;
    recognition.interimResults = false;
    recognition.maxAlternatives = 1;
    let transcript = "";

    recognition.onstart = () => {
      if (operation !== voiceOperationRef.current) return;
      setVoiceState("recording");
      setVoiceStatus(VOICE_RECORDING_STATUS);
    };
    recognition.onsoundstart = () => {
      if (operation === voiceOperationRef.current) setNativeSoundDetected(true);
    };
    recognition.onsoundend = () => {
      if (operation === voiceOperationRef.current) setNativeSoundDetected(false);
    };
    recognition.onresult = (event) => {
      if (operation !== voiceOperationRef.current) return;
      transcript = "";
      for (let index = 0; index < event.results.length; index += 1) {
        if (event.results[index].isFinal) transcript += `${event.results[index][0].transcript} `;
      }
    };
    recognition.onerror = (event) => {
      if (operation !== voiceOperationRef.current) return;
      const message = event.error === "not-allowed"
        ? "دسترسی میکروفن رد شد. مجوز Microphone را برای flyagent.ir در تنظیمات مرورگر فعال کنید."
        : event.error === "service-not-allowed"
          ? "سرویس تشخیص گفتار این مرورگر در دسترس نیست."
          : event.error === "audio-capture"
            ? "میکروفن در دسترس نیست یا برنامه دیگری از آن استفاده می‌کند."
            : event.error === "no-speech"
              ? "صدایی تشخیص داده نشد؛ دوباره تلاش کنید."
              : event.error === "network"
                ? "سرویس تشخیص گفتار این مرورگر در دسترس نیست. مرورگر را به‌روزرسانی کنید یا درخواستتان را تایپ کنید."
                : "تبدیل زنده صدا به متن انجام نشد؛ دوباره تلاش کنید.";
      setVoiceFailure(message);
    };
    recognition.onend = () => {
      if (operation !== voiceOperationRef.current) return;
      recognitionRef.current = null;
      sendVoiceTranscript(operation, chatId, transcript);
    };

    try {
      recognition.start();
    } catch {
      setVoiceFailure("شروع تشخیص گفتار ممکن نشد؛ دوباره تلاش کنید.");
    }
  }

  async function startServerVoiceRecording(operation: number, chatId: number) {
    const levels = Array<number>(VOICE_WAVEFORM_BARS).fill(0);
    const meter = createVoiceMeter((level) => {
      levels.shift();
      levels.push(level);
      waveformRef.current?.querySelectorAll("span").forEach((bar, index) => {
        bar.style.setProperty("--wave-level", String(0.12 + levels[index] * 0.88));
      });
    });
    voiceMeterRef.current = meter;
    let stream: MediaStream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: true, noiseSuppression: true, channelCount: 1 },
        video: false,
      });
    } catch (reason) {
      if (operation !== voiceOperationRef.current) return;
      const name = reason instanceof DOMException ? reason.name : "";
      const message = name === "NotAllowedError" || name === "PermissionDeniedError"
        ? "دسترسی میکروفن رد شد. مجوز میکروفن را برای flyagent.ir در مرورگر و تنظیمات دستگاه فعال کنید."
        : name === "NotFoundError" || name === "DevicesNotFoundError"
          ? "میکروفنی روی این دستگاه پیدا نشد."
          : name === "SecurityError"
            ? "مرورگر به دلیل تنظیم امنیتی اجازه میکروفن نمی‌دهد؛ HTTPS و مجوز سایت را بررسی کنید."
            : "شروع ضبط صدا ناموفق بود؛ میکروفن را بررسی و دوباره تلاش کنید.";
      setVoiceFailure(message);
      return;
    }
    if (operation !== voiceOperationRef.current) {
      stream.getTracks().forEach((track) => track.stop());
      return;
    }

    mediaStreamRef.current = stream;
    const mimeType = getRecordingMimeType();
    let recorder: MediaRecorder;
    try {
      recorder = new MediaRecorder(stream, mimeType ? { mimeType } : undefined);
    } catch {
      stopMediaStream();
      setVoiceFailure("فرمت ضبط صوت در این مرورگر قابل استفاده نیست.");
      return;
    }

    mediaRecorderRef.current = recorder;
    const chunks: Blob[] = [];
    recorder.ondataavailable = (event) => {
      if (operation === voiceOperationRef.current && event.data.size > 0) chunks.push(event.data);
    };
    recorder.onerror = () => {
      if (operation === voiceOperationRef.current) setVoiceFailure("هنگام ضبط صدا خطایی رخ داد؛ دوباره تلاش کنید.");
    };
    recorder.onstop = async () => {
      if (operation !== voiceOperationRef.current) return;
      clearVoiceTimeout();
      stopMediaStream();
      mediaRecorderRef.current = null;
      const resolvedType = recorder.mimeType || mimeType || chunks[0]?.type || "audio/webm";
      const audio = new Blob(chunks, { type: resolvedType.split(";", 1)[0] });
      if (audio.size < 64) {
        setVoiceFailure("صدای کافی ضبط نشد؛ دوباره تلاش کنید و کمی بیشتر صحبت کنید.");
        return;
      }
      setVoiceState("processing");
      setVoiceStatus(VOICE_PROCESSING_STATUS);
      const controller = new AbortController();
      transcriptionAbortRef.current = controller;
      try {
        const result = await api.transcribeSpeech(token, audio, controller.signal, speechProvider);
        sendVoiceTranscript(operation, chatId, result.text);
      } catch (reason) {
        if (operation !== voiceOperationRef.current) return;
        const message = reason instanceof Error
          ? `تبدیل صدا به متن انجام نشد: ${reason.message}`
          : "تبدیل صدا به متن انجام نشد؛ دوباره تلاش کنید.";
        setVoiceFailure(message);
      } finally {
        if (transcriptionAbortRef.current === controller) transcriptionAbortRef.current = null;
      }
    };

    try {
      recorder.start(250);
      meter?.connect(stream);
      setVoiceState("recording");
      setVoiceStatus(VOICE_RECORDING_STATUS);
      voiceTimeoutRef.current = window.setTimeout(() => {
        if (operation === voiceOperationRef.current && recorder.state === "recording") stopVoiceInput();
      }, 45_000);
    } catch {
      setVoiceFailure("شروع ضبط صدا ناموفق بود؛ دوباره تلاش کنید.");
    }
  }

  function toggleVoiceInput() {
    if (voiceState === "recording") {
      stopVoiceInput();
      return;
    }
    if (voiceState === "requesting" || voiceState === "processing") {
      cancelVoiceInput();
      return;
    }
    if (chatIsLimited || loading || !conversationId) return;
    setError("");
    if (!window.isSecureContext) {
      setVoiceFailure("اتصال امن نیست؛ ورودی صوتی فقط روی HTTPS معتبر یا localhost فعال می‌شود.");
      return;
    }

    const operation = ++voiceOperationRef.current;
    setNativeSoundDetected(false);
    setVoiceState("requesting");
    setVoiceStatus("در انتظار اجازه میکروفن…");
    if (canRecordMicrophone()) {
      void startServerVoiceRecording(operation, conversationId);
      return;
    }
    const Recognition = getSpeechRecognition();
    if (Recognition) startNativeRecognition(Recognition, operation, conversationId);
    else setVoiceFailure("این مرورگر ضبط صدا را پشتیبانی نمی‌کند. مرورگر را به‌روزرسانی کنید یا درخواستتان را تایپ کنید.");
  }

  function chooseAttachment(file?: File) {
    if (!file) return;
    if (file.size > 5 * 1024 * 1024) {
      setError("حجم فایل باید کمتر از ۵ مگابایت باشد");
      return;
    }
    if (file.type !== "application/pdf" && !file.type.startsWith("image/")) {
      setError("فقط تصویر یا PDF قابل ارسال است");
      return;
    }
    setError("");
    setAttachment(file);
  }

  function updatePassenger(index: number, patch: Partial<PassengerDraft>) {
    setPassengerDrafts((current) => current.map((item, itemIndex) => (
      itemIndex === index ? { ...item, ...patch } : item
    )));
  }

  function updatePassengerBirthDate(
    index: number,
    part: "year" | "month" | "day",
    value: string,
  ) {
    setPassengerDrafts((current) => current.map((item, itemIndex) => {
      if (itemIndex !== index) return item;
      const parts = { ...jalaliDateParts(item.birth_date_display), [part]: value };
      const maximumDay = jalaliMonthDays(parts.month);
      if (parts.day && Number(parts.day) > maximumDay) parts.day = "";
      const display = `${parts.year}/${parts.month}/${parts.day}`;
      return {
        ...item,
        birth_date_display: display,
        birth_date: parts.year && parts.month && parts.day ? jalaliDateToIso(display) : "",
      };
    }));
  }

  async function openPassengerStep(selection: TripSelection) {
    setError("");
    setLoading(true);
    try {
      const saved = await api.listPassengers(token);
      setSavedPassengers(saved);
      setPassengerDrafts((current) => Array.from(
        { length: travelerCount },
        (_, index) => current[index] ?? emptyPassenger(),
      ));
      setSelectedFlight(selection.flight);
      setSelectedReturnFlight(selection.returnFlight);
      setSelectedHotel(selection.hotel);
      setScreen("passenger");
    } catch (err) {
      setError(err instanceof Error ? err.message : "دریافت مسافران ناموفق بود");
    } finally {
      setLoading(false);
    }
  }

  async function extractDocument(index: number, file?: File) {
    if (!file) return;
    const draft = passengerDrafts[index];
    updatePassenger(index, { uploading: true });
    setError("");
    try {
      const result = await api.extractDocument(token, draft.document_type, file);
      updatePassenger(index, {
        first_name: result.first_name,
        last_name: result.last_name,
        document_type: result.document_type,
        document_number: result.document_number,
        birth_date: result.birth_date,
        birth_date_display: persianNumericDate(result.birth_date),
        ocrExtracted: true,
        ocrConfirmed: false,
        ocrSimulated: result.simulated,
        ocrWarning: result.warning,
        uploading: false,
      });
    } catch (err) {
      updatePassenger(index, { uploading: false });
      setError(err instanceof Error ? err.message : "خواندن اطلاعات مدرک ناموفق بود");
    }
  }

  function openPassengerDetails(index: number) {
    updatePassenger(index, { mode: "manual", savedPassengerId: undefined });
    setEditingPassengerIndex(index);
    setScreen("passengerDetails");
  }

  async function savePassengerDetails(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const passenger = passengerDrafts[editingPassengerIndex];
    if (!passenger.birth_date) {
      setError("تاریخ تولد شمسی معتبر وارد کنید؛ مثلاً ۱۳۷۵/۰۵/۱۲");
      return;
    }
    if (passenger.ocrExtracted && !passenger.ocrConfirmed) {
      setError("اطلاعات استخراج‌شده را بررسی و تایید کنید");
      return;
    }
    setError("");
    if (passengerDrafts.every(passengerIsComplete)) {
      await createDraftBooking();
    } else {
      setScreen("passenger");
    }
  }

  async function createDraftBooking() {
    if (!selectionsComplete || !conversationId) return;
    if (passengerDrafts.length !== travelerCount) {
      setError("تعداد اطلاعات مسافران با تعداد سفر یکسان نیست");
      return;
    }
    if (passengerDrafts.some((passenger) => !passengerIsComplete(passenger))) {
      setError("مشخصات همه مسافران را تکمیل کنید");
      return;
    }
    if (passengerDrafts.some((passenger) => passenger.ocrExtracted && !passenger.ocrConfirmed)) {
      setError("اطلاعات استخراج‌شده را تایید یا ویرایش کنید");
      return;
    }
    setLoading(true);
    setError("");
    try {
      const passengers = await Promise.all(passengerDrafts.map(async (draft) => {
        if (draft.mode === "saved") {
          if (!draft.savedPassengerId) throw new Error("برای هر مسافر یک گزینه ذخیره‌شده انتخاب کنید");
          return { saved_passenger_id: draft.savedPassengerId };
        }
        const passenger: PassengerInput = {
          first_name: draft.first_name.trim(),
          last_name: draft.last_name.trim(),
          document_type: draft.document_type,
          document_number: draft.document_number.trim(),
          birth_date: draft.birth_date,
        };
        if (draft.savePassenger) {
          const saved = await api.createPassenger(token, passenger);
          return { saved_passenger_id: saved.id };
        }
        return passenger;
      }));
      const result = await api.createBooking(token, {
        conversation_id: conversationId,
        flight_id: selectedFlight?.id,
        return_flight_id: selectedReturnFlight?.id,
        hotel_id: selectedHotel?.id,
        expected_flight_price_irr: selectedFlight?.price_irr,
        expected_return_flight_price_irr: selectedReturnFlight?.price_irr,
        expected_hotel_price_per_night_irr: selectedHotel?.price_per_night_irr,
        travelers: travelerCount,
        check_in: collected.departure_date,
        check_out: collected.return_date,
        passengers,
      });
      setBooking(result);
      setScreen("invoice");
    } catch (err) {
      setError(err instanceof Error ? err.message : "ساخت رزرو ناموفق بود");
    } finally {
      setLoading(false);
    }
  }

  async function makeBooking(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    await createDraftBooking();
  }

  async function pay() {
    if (!booking || loading) return;
    setError("");
    setLoading(true);
    try {
      const result = await api.pay(token, booking.id, `flyagent-payment-${booking.id}`);
      setBooking(result);
      if (result.status === "PAID") setScreen("success");
      else setError("پرداخت موفق نبود؛ دوباره تلاش کنید.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "پرداخت ناموفق بود");
    } finally {
      setLoading(false);
    }
  }

  function continueAfterBooking(text = "") {
    setActiveResultsMessageId(undefined);
    setFlights([]);
    setReturnFlights([]);
    setHotels([]);
    setSelectedFlight(undefined);
    setSelectedReturnFlight(undefined);
    setSelectedHotel(undefined);
    setPassengerDrafts([]);
    setBooking(undefined);
    setInput(text);
    setScreen("chat");
  }

  return (
    <main className="app-shell">
      <header className={`topbar ${screen === "home" ? "home-topbar" : ""}`}>
        {screen === "home" ? <>
          <strong className="flytoday-logo">فلای‌تودی</strong>
          <span className="membership-pill">نقره‌ای</span>
        </> : <>
          <span className="brand-mark"><Plane size={18} /></span>
          <strong>فلای‌ایجنت</strong>
          {screen === "chat"
            ? <button type="button" className="topbar-home-button" disabled={loading} onClick={() => setScreen("home")}><Home size={16} /> صفحه اصلی</button>
            : <span />}
        </>}
      </header>

      {screen === "login" && <section className="page login-page">
        <div className="hero-icon"><Sparkles /></div>
        <h1>سفر بعدی، با یک گفتگو</h1>
        <p className="muted">برای ورود به محیط تست، شماره موبایل و کد ثابت را وارد کنید.</p>
        <form onSubmit={login} className="stack card">
          <label>شماره موبایل<input value={phone} onChange={(e) => setPhone(e.target.value)} inputMode="tel" /></label>
          <label>کد ورود<input value={otp} onChange={(e) => setOtp(e.target.value)} inputMode="numeric" /></label>
          <button disabled={loading}>{loading ? "در حال ورود…" : "ورود"}</button>
        </form>
      </section>}

      {screen === "home" && <section className="page home-page">
        <div className="service-grid">
          {travelServices.map((service) => <div className="service-item" key={service.label}>
            <span className="service-icon" aria-hidden="true">{service.icon}</span>
            {service.badge && <span className="service-badge">{service.badge}</span>}
            <strong>{service.label}</strong>
          </div>)}
        </div>
        <div className="agent-banner">
          <span className="banner-icon"><Bot /></span>
          <div><h1>دستیار هوش مصنوعی</h1><p>نوع سرویس، مقصد و تاریخ را بگو؛ گزینه مناسب سفرت را پیدا می‌کنیم.</p></div>
          <button onClick={openChat} disabled={loading}>دستیار هوش مصنوعی</button>
        </div>
        <div className="popular-head"><h2>پرواز به مقاصد پرطرفدار</h2><span>مشاهده همه</span></div>
        <div className="destination-tabs"><button className="active">داخلی</button><button>خارجی</button></div>
        <div className="destination-list">
          <button onClick={openChat}><span>تهران ← کیش</span><small>پرواز و هتل</small><strong>مشاهده</strong></button>
          <button onClick={openChat}><span>تهران ← شیراز</span><small>پرواز و هتل</small><strong>مشاهده</strong></button>
        </div>
        <nav className="bottom-nav">
          <button className="active"><Home /><span>خانه</span></button>
          <button><Search /><span>خدمات</span></button>
          <button><Luggage /><span>سفرها</span></button>
          <button><UserRound /><span>حساب کاربری</span></button>
        </nav>
      </section>}

      {screen === "chat" && <section className={`chat-page${voiceState === "recording" ? " is-recording" : ""}${showOpenAIVoiceNotice ? " external-voice" : ""}`}>
        <div className="messages">
          {messages.map((message) => {
            const activeResults = activeResultsMessageId === message.id;
            const resultCardsDisabled = !activeResults || Boolean(message.inventoryAdmin);
            const hasOptions = Boolean(message.flights?.length || message.returnFlights?.length || message.hotels?.length);
            const selectionHint = roundTrip
              ? (requestedServiceType === "bundle" ? "یک پرواز رفت، یک پرواز برگشت و یک هتل انتخاب کنید." : "یک پرواز رفت و یک پرواز برگشت انتخاب کنید.")
              : requestedServiceType === "bundle" ? "یک پرواز و یک هتل انتخاب کنید."
                : requestedServiceType === "hotel" ? "یک هتل انتخاب کنید." : "یک پرواز انتخاب کنید.";
            return <div key={message.id} className={`message-turn ${message.role}`}>
              <div className={`bubble ${message.role}`}>
                {message.attachmentName && <span className="bubble-attachment"><Paperclip size={15} />{message.attachmentName}</span>}
                {message.text}
              </div>
              {message.role === "assistant" && message.missingField === "travelers"
                && message.id === messages.at(-1)?.id && <div className="traveler-quick-replies" role="group" aria-label="انتخاب تعداد مسافران">
                  {[1, 2, 3, 4].map((count) => <button type="button" key={count}
                    disabled={selectionLocked} onClick={() => void chooseTravelerCount(count)}>
                    {toPersianDigits(String(count))} نفر
                  </button>)}
                  <button type="button" className="custom-traveler-count" disabled={selectionLocked}
                    onClick={() => chatInputRef.current?.focus()}>تعداد دیگر را وارد کنید، مثلاً ۵ نفر</button>
                </div>}
              {activeResults && !message.inventoryAdmin && hasOptions && <p className="selection-hint">برای ادامه {selectionHint} برای لغو، دوباره روی کارت بزنید.</p>}
              {!activeResults && !message.inventoryAdmin && hasOptions && <p className="history-label">نتایج قبلی این گفتگو</p>}
              <FlightResults title={message.roundTrip ? "پروازهای رفت" : "پروازها"} options={message.flights ?? []} disabled={resultCardsDisabled} locked={selectionLocked}
                selected={activeResults ? selectedFlight : undefined}
                isCompatible={(flight) => !selectedReturnFlight || compatibleReturn(flight, selectedReturnFlight)}
                onSelect={(flight) => setSelectedFlight((current) => current?.id === flight.id ? undefined : flight)} />
              <FlightResults title="پروازهای برگشت" options={message.returnFlights ?? []} disabled={resultCardsDisabled} locked={selectionLocked}
                selected={activeResults ? selectedReturnFlight : undefined}
                isCompatible={(flight) => !selectedFlight || compatibleReturn(selectedFlight, flight)}
                onSelect={(flight) => setSelectedReturnFlight((current) => current?.id === flight.id ? undefined : flight)} />
              {(message.hotels?.length ?? 0) > 0 && <div className="results"><h3>هتل‌ها ({new Intl.NumberFormat("fa-IR").format(message.hotels?.length ?? 0)})</h3>{message.hotels?.map((hotel) => <button disabled={resultCardsDisabled || selectionLocked} className={`result-card ${resultCardsDisabled ? "inventory-view" : ""} ${activeResults && selectedHotel?.id === hotel.id ? "selected" : ""}`} key={hotel.id} onClick={() => activeResults && !message.inventoryAdmin && setSelectedHotel((current) => current?.id === hotel.id ? undefined : hotel)}><span><strong>{hotel.name}</strong><small>{hotel.city} · {"★".repeat(hotel.stars)} · {new Intl.NumberFormat("fa-IR").format(hotel.available_rooms)} اتاق خالی</small><small>حداکثر {new Intl.NumberFormat("fa-IR").format(hotel.max_guests)} مهمان · هر شب</small></span><b>{money(hotel.price_per_night_irr)}</b></button>)}</div>}
            </div>;
          })}
          {selectionsComplete && <button className="sticky-action" onClick={() => void openPassengerStep(selectedTrip)} disabled={selectionLocked}>ادامه با {selectionLabel}</button>}
        </div>
        {messages.length === 1 && !attachment && !chatIsLimited && <button className="sample-prompt" onClick={() => setInput(demoPrompt)}>استفاده از درخواست نمونه</button>}
        <form className={`composer ${attachment ? "has-attachment" : ""}`} onSubmit={send}>
          {chatIsLimited && <div className="chat-limit-notice">این چت تا حدود {new Intl.NumberFormat("fa-IR").format(chatLimitMinutes)} دقیقه دیگر محدود است. برای جست‌وجوی عمومی به سایت اصلی فلای‌تودی مراجعه کنید.</div>}
          {showOpenAIVoiceNotice && <small id="voice-provider-note" className="voice-provider-note">صدای ضبط‌شده برای تبدیل به متن به OpenAI ارسال می‌شود.</small>}
          {voiceStatus && <div className={`voice-status ${voiceState}`}>
            <div className="voice-status-content">
              <span role="status">{voiceStatus}</span>
              {voiceState === "recording" && <div className={`voice-waveform${nativeSoundDetected ? " sound-detected" : ""}`} ref={waveformRef} aria-hidden="true">
                {Array.from({ length: VOICE_WAVEFORM_BARS }, (_, index) => <span key={index} />)}
              </div>}
            </div>
            <div className="voice-status-actions">
              {(voiceState === "requesting" || voiceState === "recording" || voiceState === "processing") && <button type="button" className="voice-cancel" onClick={() => cancelVoiceInput()}>لغو</button>}
              {(voiceState === "error" || voiceState === "cancelled") && <button type="button" onClick={toggleVoiceInput}>تلاش دوباره</button>}
            </div>
          </div>}
          {attachment && <div className="attachment-preview"><Paperclip size={15} /><span>{attachment.name}</span><button type="button" aria-label="حذف پیوست" onClick={() => setAttachment(undefined)}><X size={15} /></button></div>}
          <label className={`attach-button ${chatIsLimited || voiceBusy ? "disabled" : ""}`} aria-label="افزودن فایل"><Paperclip size={20} /><input disabled={chatIsLimited || loading || voiceBusy} type="file" accept="image/*,.pdf" onChange={(event) => chooseAttachment(event.target.files?.[0])} /></label>
          <button type="button" className={`voice-button ${voiceState === "recording" ? "listening" : ""}`} aria-label={voiceState === "recording" ? "پایان و ارسال ویس" : "ورودی صوتی فارسی"} aria-describedby={showOpenAIVoiceNotice ? "voice-provider-note" : undefined} disabled={chatIsLimited || loading || voiceState === "requesting" || voiceState === "processing"} onClick={toggleVoiceInput}>{voiceState === "recording" ? <Square size={19} /> : <Mic size={20} />}</button>
          <input ref={chatInputRef} disabled={chatIsLimited || loading} value={input} onChange={(e) => setInput(e.target.value)} placeholder={chatIsLimited ? "چت موقتاً محدود شده است" : voiceState === "recording" ? "در حال ضبط…" : voiceState === "processing" ? "در حال تبدیل صدا…" : messages.at(-1)?.missingField === "travelers" ? "تعداد مسافران را بنویسید، مثلاً ۵ نفر" : "مسیر، تاریخ یا فایل سفر…"} />
          <button className="send-button" aria-label="ارسال" disabled={chatIsLimited || loading || voiceBusy}><Send size={18} /></button>
        </form>
      </section>}

      {screen === "passenger" && <section className="page passenger-page">
        <button type="button" className="back-button" onClick={() => setScreen("chat")}><ArrowRight size={19} /> بازگشت به چت و تغییر انتخاب‌ها</button>
        <h1>انتخاب مسافران</h1>
        <p className="muted">برای هر یک از {new Intl.NumberFormat("fa-IR").format(travelerCount)} مسافر، مشخصات جدید وارد کنید یا از مسافران ذخیره‌شده انتخاب کنید.</p>
        <form className="stack passenger-form" onSubmit={makeBooking}>
          {passengerDrafts.map((passenger, index) => <div className="passenger-block card" key={index}>
            <h2>مسافر {new Intl.NumberFormat("fa-IR").format(index + 1)}</h2>
            <button type="button" className={`manual-entry ${passenger.mode === "manual" && passenger.first_name ? "completed" : ""}`} onClick={() => openPassengerDetails(index)}>
              <span><strong>{passenger.mode === "manual" && passenger.first_name ? `${passenger.first_name} ${passenger.last_name}` : "ورود مشخصات مسافر"}</strong><small>{passenger.mode === "manual" && passenger.first_name ? "مشخصات ثبت شده؛ برای ویرایش بزنید" : "نام، مدرک و تاریخ تولد"}</small></span>
              <ArrowRight size={19} />
            </button>
            <div className="passenger-divider"><span>یا انتخاب از مسافران من</span></div>
            <div className="saved-list">
              {savedPassengers.length === 0 && <p className="empty-state">هنوز مسافر ذخیره‌شده‌ای ندارید.</p>}
              {savedPassengers.map((saved) => <button
                type="button"
                key={saved.id}
                className={`saved-card ${passenger.savedPassengerId === saved.id ? "selected" : ""}`}
                disabled={passengerDrafts.some((other, slot) => slot !== index && other.mode === "saved" && other.savedPassengerId === saved.id)}
                onClick={() => updatePassenger(index, { mode: "saved", savedPassengerId: saved.id })}
              >
                <span><strong>{saved.first_name} {saved.last_name}</strong><small>{saved.document_type === "passport" ? "پاسپورت" : "کارت ملی"} · {saved.document_number_masked}</small><small>تولد {persianNumericDate(saved.birth_date)}</small></span>
                {passenger.savedPassengerId === saved.id && <Check size={18} />}
              </button>)}
            </div>
          </div>)}
          <button disabled={loading}>{loading ? "در حال بازبینی ظرفیت و قیمت…" : "مورد تأیید است؛ نمایش فاکتور و پرداخت"}</button>
        </form>
      </section>}

      {screen === "passengerDetails" && passengerDrafts[editingPassengerIndex] && (() => {
        const passenger = passengerDrafts[editingPassengerIndex];
        const birthParts = jalaliDateParts(passenger.birth_date_display);
        const onlyThisPassengerRemains = passengerDrafts.every((draft, index) => index === editingPassengerIndex || passengerIsComplete(draft));
        return <section className="page passenger-details-page">
          <button type="button" className="back-button" onClick={() => setScreen("passenger")}><ArrowRight size={19} /> بازگشت</button>
          <h1>مشخصات مسافر</h1>
          <p className="muted">اطلاعات مسافر {new Intl.NumberFormat("fa-IR").format(editingPassengerIndex + 1)} را وارد و تایید کنید.</p>
          <form className="stack card" onSubmit={savePassengerDetails}>
            <label>نوع مدرک<select value={passenger.document_type} onChange={(event) => updatePassenger(editingPassengerIndex, { document_type: event.target.value as PassengerInput["document_type"], ocrExtracted: false, ocrConfirmed: false, ocrSimulated: false })}><option value="national_id">کارت ملی</option><option value="passport">پاسپورت</option></select></label>
            <label className="upload-box"><FileScan size={22} /><span>{passenger.uploading ? "در حال خواندن تصویر…" : "بارگذاری تصویر کارت ملی یا پاسپورت"}</span><small>OCR روی سرور انجام می‌شود و تصویر پس از پردازش حذف می‌شود.</small><input type="file" accept="image/jpeg,image/png,image/webp,image/tiff" capture="environment" disabled={passenger.uploading} onChange={(event) => void extractDocument(editingPassengerIndex, event.target.files?.[0])} /></label>
            {passenger.ocrExtracted && <div className="ocr-notice"><span className="simulation-badge">{passenger.ocrSimulated ? "آزمایشی" : "OCR محلی"}</span><p>{passenger.ocrWarning}</p></div>}
            <label>نام<input required value={passenger.first_name} onChange={(event) => updatePassenger(editingPassengerIndex, { first_name: event.target.value })} /></label>
            <label>نام خانوادگی<input required value={passenger.last_name} onChange={(event) => updatePassenger(editingPassengerIndex, { last_name: event.target.value })} /></label>
            <label>{passenger.document_type === "passport" ? "شماره پاسپورت" : "کد ملی"}<input required minLength={5} value={passenger.document_number} onChange={(event) => updatePassenger(editingPassengerIndex, { document_number: event.target.value })} /></label>
            <fieldset className="jalali-date-field">
              <legend>تاریخ تولد شمسی</legend>
              <div className="jalali-date-picker" dir="rtl">
                <label>روز<select required aria-label="روز تولد" value={birthParts.day} onChange={(event) => updatePassengerBirthDate(editingPassengerIndex, "day", event.target.value)}><option value="">روز</option>{Array.from({ length: jalaliMonthDays(birthParts.month) }, (_, index) => index + 1).map((day) => <option value={day} key={day}>{toPersianDigits(String(day))}</option>)}</select></label>
                <label>ماه<select required aria-label="ماه تولد" value={birthParts.month} onChange={(event) => updatePassengerBirthDate(editingPassengerIndex, "month", event.target.value)}><option value="">ماه</option>{JALALI_MONTHS.map((month, index) => <option value={index + 1} key={month}>{month}</option>)}</select></label>
                <label>سال<select required aria-label="سال تولد" value={birthParts.year} onChange={(event) => updatePassengerBirthDate(editingPassengerIndex, "year", event.target.value)}><option value="">سال</option>{jalaliBirthYears.map((year) => <option value={year} key={year}>{toPersianDigits(String(year))}</option>)}</select></label>
              </div>
              {passenger.birth_date && <small className="selected-birth-date">تاریخ انتخاب‌شده: {persianNumericDate(passenger.birth_date)}</small>}
              {birthParts.year && birthParts.month && birthParts.day && !passenger.birth_date && <small className="date-error">این تاریخ در تقویم شمسی معتبر نیست.</small>}
            </fieldset>
            {passenger.ocrExtracted && <label className="checkbox-row"><input type="checkbox" required checked={passenger.ocrConfirmed} onChange={(event) => updatePassenger(editingPassengerIndex, { ocrConfirmed: event.target.checked })} /><span>اطلاعات استخراج‌شده بالا را با مدرک تطبیق داده و تایید کرده‌ام.</span></label>}
            <label className="checkbox-row"><input type="checkbox" checked={passenger.savePassenger} onChange={(event) => updatePassenger(editingPassengerIndex, { savePassenger: event.target.checked })} /><span>این مسافر در حساب من ذخیره شود.</span></label>
            <button disabled={loading}>{loading ? "در حال ساخت پیش‌فاکتور…" : onlyThisPassengerRemains ? "مورد تأیید است؛ نمایش فاکتور و پرداخت" : "مورد تأیید است؛ بازگشت به مسافران"}</button>
          </form>
        </section>;
      })()}

      {screen === "invoice" && booking && <section className="page">
        <h1>پیش‌فاکتور</h1>
        <p className="muted">رزرو برای {new Intl.NumberFormat("fa-IR").format(booking.travelers)} مسافر، پس از بازبینی قیمت و ظرفیت ساخته شد.</p>
        <div className="card invoice">
          <InvoiceFlight title={booking.return_flight_id ? "پرواز رفت" : "پرواز"}
            flight={booking.itinerary?.outbound ?? selectedFlight}
            total={booking.outbound_flight_total_irr ?? booking.flight_total_irr} />
          {booking.return_flight_id && <InvoiceFlight title="پرواز برگشت"
            flight={booking.itinerary?.inbound ?? selectedReturnFlight} total={booking.return_flight_total_irr} />}
          <div className="invoice-line">
            <div className="invoice-detail">
              <span>هتل</span>
              {(booking.itinerary?.hotel ?? selectedHotel) && <strong>{booking.itinerary?.hotel?.name ?? selectedHotel?.name}</strong>}
              {booking.itinerary?.hotel && <small>{booking.itinerary.hotel.city} · {persianDate(booking.itinerary.hotel.check_in)} تا {persianDate(booking.itinerary.hotel.check_out)}</small>}
            </div>
            <b>{booking.itinerary?.hotel || selectedHotel || booking.hotel_total_irr > 0 ? money(booking.hotel_total_irr) : "انتخاب نشده"}</b>
          </div>
          <hr /><p className="total"><span>مبلغ قابل پرداخت</span><b>{money(booking.total_irr)}</b></p>
        </div>
        <div className="notice">پیش از پرداخت، قوانین و جریمه لغو خدمات انتخاب‌شده را بررسی کنید. پرداخت در محیط شبیه‌سازی انجام می‌شود و مبلغی از حساب بانکی کسر نخواهد شد.</div>
        <button className="pay-button" onClick={pay} disabled={loading}><CreditCard size={18} /> پرداخت</button>
      </section>}

      {screen === "success" && booking && <section className="page success-page"><div className="success-icon"><Check /></div><h1>رزرو ثبت شد</h1><p>کد پیگیری</p><strong className="tracking">{booking.tracking_code}</strong><p className="muted">این پرداخت شبیه‌سازی شده است و مبلغی از حساب بانکی کسر نشده است.</p><button type="button" className="secondary-action" onClick={() => continueAfterBooking()}>ادامه گفتگو</button>{selectedFlight && !selectedHotel && <button type="button" className="secondary-action" onClick={() => continueAfterBooking(`فقط هتل در ${String(collected.destination ?? "مقصد")} می‌خواهم`)}>مشاهده هتل‌های مقصد</button>}</section>}

      {error && <div className="error" onClick={() => setError("")}>{error}</div>}
    </main>
  );
}
