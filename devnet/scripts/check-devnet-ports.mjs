import net from "node:net";

const ports = [8080, 10000];

function isListening(port) {
  return new Promise((resolve) => {
    const socket = net.createConnection({ host: "127.0.0.1", port });
    socket.setTimeout(500);
    socket.once("connect", () => {
      socket.destroy();
      resolve(true);
    });
    socket.once("error", () => resolve(false));
    socket.once("timeout", () => {
      socket.destroy();
      resolve(false);
    });
  });
}

const occupied = (await Promise.all(ports.map(isListening))).flatMap((active, index) =>
  active ? [ports[index]] : [],
);

if (occupied.length) {
  console.error(`Refusing to start Yaci: localhost port(s) already in use: ${occupied.join(", ")}.`);
  process.exitCode = 1;
}