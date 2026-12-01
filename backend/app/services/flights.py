from app.ports import FlightQuote


def is_compatible_return(outbound: FlightQuote, inbound: FlightQuote) -> bool:
    return (
        outbound.origin == inbound.destination
        and outbound.destination == inbound.origin
        and (inbound.departure_date, inbound.departure_time)
        > (outbound.departure_date, outbound.departure_time)
    )
