import { ClockIcon, MapPinIcon } from "@phosphor-icons/react";
import { Link } from "wouter";
import type { Place } from "./api";
import { capital } from "./data";
import { FoundIcon, LostIcon } from "./parts";

export function DeskFacts({ place }: { place: Pick<Place, "desk" | "hours"> }) {
  if (!place.desk && !place.hours) return null;
  return (
    <p className="desk-facts">
      {place.desk && <span><MapPinIcon size={20} weight="fill" aria-hidden="true" />{capital(place.desk)}</span>}
      {place.hours && <span><ClockIcon size={20} weight="fill" aria-hidden="true" />{place.hours}</span>}
    </p>
  );
}

/** Lost is the hole that a thing leaves behind. Found is the thing. */
export function StartPanels({ lost, found }: { lost: string; found: string }) {
  return (
    <nav className="panels" aria-label="Start here">
      <Link href={lost} className="panel panel-lost">
        <span><LostIcon size={26} weight="fill" aria-hidden="true" /><strong>I lost something</strong>Show a photo or describe it, and we look for it.</span>
        <i className="hole" aria-hidden="true" />
      </Link>
      <Link href={found} className="panel panel-found">
        <span><FoundIcon size={26} weight="fill" aria-hidden="true" /><strong>I found something</strong>One photo is enough. We work out the rest.</span>
        <img src="/things/backpack.webp" alt="" width={499} height={620} />
      </Link>
    </nav>
  );
}
