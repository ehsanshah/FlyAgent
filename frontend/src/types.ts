export type Flight = {
  id: number;
  origin: string;
  destination: string;
  departure_date: string;
  departure_time: string;
  airline: string;
  flight_number: string;
  aircraft_model: string;
  price_irr: number;
  capacity: number;
  total_seats: number;
};

export type Hotel = {
  id: number;
  city: string;
  name: string;
  stars: number;
  price_per_night_irr: number;
  max_guests: number;
  amenities: string;
  available_rooms: number;
};

export type ChatReply = {
  reply: string;
  missing_field: string | null;
  collected: Record<string, string | number | boolean | null>;
  flights: Flight[];
  return_flights: Flight[];
  hotels: Hotel[];
  inventory_admin: boolean;
  limited: boolean;
  retry_after_seconds: number | null;
  refined_service?: "flight" | "return_flight" | "hotel" | null;
  preserve_results?: boolean;
  confirm_selection?: boolean;
};

export type ChatAttachmentReply = {
  reply: string;
  simulated: boolean;
  stored: boolean;
  limited: boolean;
  retry_after_seconds: number | null;
};

export type BookedFlight = Pick<Flight, "airline" | "flight_number" | "origin" | "destination" | "departure_date" | "departure_time">;

export type Booking = {
  id: number;
  status: string;
  travelers: number;
  nights: number;
  flight_total_irr: number;
  return_flight_id: number | null;
  outbound_flight_total_irr: number;
  return_flight_total_irr: number;
  hotel_total_irr: number;
  total_irr: number;
  tracking_code: string | null;
  itinerary?: {
    outbound: BookedFlight | null;
    inbound: BookedFlight | null;
    hotel: { name: string; city: string; check_in: string; check_out: string } | null;
  } | null;
};

export type PassengerInput = {
  first_name: string;
  last_name: string;
  document_type: "national_id" | "passport";
  document_number: string;
  birth_date: string;
};

export type SavedPassenger = {
  id: number;
  first_name: string;
  last_name: string;
  document_type: "national_id" | "passport";
  document_number_masked: string;
  birth_date: string;
};

export type OCRResult = PassengerInput & {
  simulated: boolean;
  warning: string;
};

export type SpeechTranscript = {
  text: string;
  language: string;
  provider: string;
  stored: boolean;
};
