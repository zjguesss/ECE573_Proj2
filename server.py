import argparse
from pathlib import Path
import random
import socket
import struct
import tempfile


HEADER = struct.Struct("!IHH")
DATA_TYPE = 0x5555
ACK_TYPE = 0xAAAA
MAX_DATAGRAM_SIZE = 65507


def payload_checksum(payload):
    if len(payload) % 2:
        payload += b"\x00"

    total = sum(word for (word,) in struct.iter_unpack("!H", payload))
    while total >> 16:
        total = (total & 0xFFFF) + (total >> 16)
    return (~total) & 0xFFFF


def ack_packet(sequence):
    return HEADER.pack(sequence, 0, ACK_TYPE)


def rdt_receive(udp_socket, output, loss_probability):
    expected_sequence = 0
    sender = None

    while True:
        packet, address = udp_socket.recvfrom(MAX_DATAGRAM_SIZE)
        if len(packet) < HEADER.size or (sender is not None and address != sender):
            continue

        sequence, checksum, packet_type = HEADER.unpack_from(packet)
        if packet_type != DATA_TYPE:
            continue

        if random.random() <= loss_probability:
            print(f"Packet loss, sequence number = {sequence}", flush=True)
            continue

        payload = packet[HEADER.size:]
        if sequence != expected_sequence or checksum != payload_checksum(payload):
            continue

        if not payload:
            return address, sequence

        sender = address
        output.write(payload)
        udp_socket.sendto(ack_packet(sequence), sender)
        expected_sequence += 1


def main():
    parser = argparse.ArgumentParser(description="Receive one file and simulate UDP packet loss.")
    parser.add_argument("port", type=int, help="UDP listen port (7735 for the project)")
    parser.add_argument("file_name", type=Path, help="path to the output file")
    parser.add_argument("p", type=float, help="packet loss probability, between 0 and 1")
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("port must be between 1 and 65535")
    if not 0 < args.p < 1:
        parser.error("p must be greater than 0 and less than 1")

    output_path = args.file_name
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as udp_socket:
            udp_socket.bind(("", args.port))
            with tempfile.TemporaryDirectory(dir=output_path.parent) as temp_dir:
                partial_path = Path(temp_dir) / "transfer"
                with partial_path.open("wb") as output:
                    print(f"Listening on UDP port {args.port}", flush=True)
                    sender, eof_sequence = rdt_receive(udp_socket, output, args.p)

                partial_path.replace(output_path)
                udp_socket.sendto(ack_packet(eof_sequence), sender)
    except OSError as error:
        parser.exit(1, f"Server error: {error}\n")
    except KeyboardInterrupt:
        parser.exit(130, "Transfer interrupted\n")

    print(f"Saved {output_path}")


if __name__ == "__main__":
    main()
