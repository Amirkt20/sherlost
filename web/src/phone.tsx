import { CopyIcon } from "@phosphor-icons/react";
import { useEffect, useMemo, useState } from "react";
import { encode } from "uqr";
import { onlyHere, useSession } from "./data";
import { Button } from "./parts";
import { Page } from "./top";

/** A code to scan. */
export function Code({ text }: { text: string }) {
  const { path, size } = useMemo(() => {
    const code = encode(text, { ecc: "M", border: 0 });
    return { size: code.size, path: code.data.flatMap((row, y) => row.map((on, x) => (on ? `M${x} ${y}h1v1h-1z` : ""))).join("") };
  }, [text]);
  return <svg className="code-to-scan" viewBox={`-2 -2 ${size + 4} ${size + 4}`} role="img" aria-label={`Code for ${text}`}><rect x="-2" y="-2" width={size + 4} height={size + 4} fill="#fff" /><path d={path} /></svg>;
}

export function Copyable({ text }: { text: string }) {
  const [copied, setCopied] = useState(false);
  return <span className="copy"><code>{text}</code><Button onClick={() => { void navigator.clipboard?.writeText(text).then(() => setCopied(true)); }}><CopyIcon size={19} weight="bold" aria-hidden="true" /> {copied ? "Copied" : "Copy"}</Button></span>;
}

/** The address of this Sherlost, for the camera of a phone. Until there is one, it tells how to get it, and waits. */
export function PhonePage() {
  const { url, borrowed, reload } = useSession();
  const alone = onlyHere(url);
  useEffect(() => {
    if (!alone) return;
    const look = setInterval(() => void reload(), 4000);
    return () => clearInterval(look);
  }, [alone, reload]);
  return (
    <Page>
      <main className="narrow phone">
        <h1>Open it on your phone</h1>
        {alone ? (
          <>
            <p>Right now only this computer can open Sherlost. One command gives it an address for phones as well. Type it in the terminal, in the folder of Sherlost:</p>
            <Copyable text="sh share.sh" />
            <p className="hint">The code to scan appears here by itself as soon as the address works. That can take some minutes.</p>
          </>
        ) : (
          <>
            <p>Point the camera of your phone at this code.</p>
            <Code text={url} />
            <Copyable text={url} />
            {borrowed
              ? <p className="hint">Everybody with this address can open your Sherlost while you share it and this computer is awake. To stop: <code>sh share.sh stop</code></p>
              : <p className="hint">To keep it like an app: on an iPhone choose Share and then Add to Home Screen, on Android choose Add to home screen in the menu.</p>}
          </>
        )}
      </main>
    </Page>
  );
}
