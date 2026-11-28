import argparse
import math
import os
import select
import socket
import struct
import time


HEADER = struct.Struct("!IHH")
DATA_TYPE = 0x5555
ACK_TYPE = 0xAAAA
MAX_DATAGRAM_SIZE = 65507
MAX_MSS = MAX_DATAGRAM_SIZE - HEADER.size
MAX_SEQUENCE_NUMBER = (1 << 32) - 1


def payload_checksum(payload):
    """
    Purpose:
    This function calculates the checksum of the payload

    Input:
     - Payload: The payload of the messages is sent to this function
    in order to calculate the checksum to validate that the message
    transfer was successful.

    Output:
     - Checksum: The checksum of the payload
    """
    if len(payload) % 2:
        payload += b"\x00"

    total = sum(word for (word,) in struct.iter_unpack("!H", payload))
    while total >> 16:
        total = (total & 0xFFFF) + (total >> 16)
    return (~total) & 0xFFFF


def data_packet(sequence, payload):
    """
    Purpose:
    The intention of this function is ot pack the sequence number, checksum
    and the data marker into an 8-byte header.

    Input:
     - Sequence:
     - Payload: The payload of the message meant to go out.

    Output:
     - Packet: The returned value is the entirety of the packed up payload
     into an 8 byte header.

    """
    return HEADER.pack(sequence, payload_checksum(payload), DATA_TYPE) + payload


def ack_sequence(packet):
    """
    Purpose:
    This function checks that the incoming packet is valid. Validity checks
    the following...
     - 8 byte long packet
     - 0 in the middle of the field
     - The Ack marker is included 0xAAAA

    Input:
     - Packet: Incoming packet to be validated

    Output:
     - If the incoming message is valid, then the sequence number is returned
     - If not, then None is returned.
    """
    if len(packet) != HEADER.size:
        return None

    sequence, reserved, packet_type = HEADER.unpack(packet)
    if reserved == 0 and packet_type == ACK_TYPE:
        return sequence
    return None


def rdt_send(udp_socket, source, window_size, mss, timeout):
    """
    Purpose:
    This function will read up to mss bytes at a time then fills
    the send window from what was being read. In the event there
    needs to be a resent packet, then the outstanding packets
    will be resent when the timer expires. Loop ends with the ACK
    arrives.

    Input:
     - UDP_Socket
     - Source
     - Window_Size
     - MSS
     - Timeout

    Output:

    """
    base = 0
    next_sequence = 0
    outstanding = {}
    eof_sent = False
    deadline = 0.0

    while not eof_sent or outstanding:
        while not eof_sent and len(outstanding) < window_size:
            payload = source.read(mss)
            packet = data_packet(next_sequence, payload)
            udp_socket.send(packet)
            if not outstanding:
                deadline = time.monotonic() + timeout
            outstanding[next_sequence] = packet
            next_sequence += 1
            eof_sent = not payload

        remaining = deadline - time.monotonic()
        if remaining > 0 and select.select([udp_socket], [], [], remaining)[0]:
            sequence = ack_sequence(udp_socket.recv(MAX_DATAGRAM_SIZE))
            if sequence is not None and base <= sequence < next_sequence:
                for acknowledged in range(base, sequence + 1):
                    del outstanding[acknowledged]
                base = sequence + 1
                deadline = time.monotonic() + timeout
            continue

        print(f"Timeout, sequence number = {base}", flush=True)
        for packet in outstanding.values():
            udp_socket.send(packet)
        deadline = time.monotonic() + timeout


def main():
    """
    Purpose:
    Main function that validates the command-line arguments and then
    opens the source binary mode. This function will also set up
    the server address using the UDP socket and calls rdt_send.

    Input:


    Output:

    """
    parser = argparse.ArgumentParser(description="Send one file over UDP using Go-Back-N.")
    parser.add_argument("server_host", help="server hostname or IPv4 address")
    parser.add_argument("port", type=int, help="server UDP port (7735 for the project)")
    parser.add_argument("file_name", help="path to the input file")
    parser.add_argument("window_size", type=int, metavar="N")
    parser.add_argument("mss", type=int, metavar="MSS", help="payload bytes per segment")
    parser.add_argument("--timeout", type=float, default=0.25, metavar="SECONDS",
                        help="retransmission timeout in seconds (default: 0.25)")
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("port must be between 1 and 65535")
    if args.window_size < 1:
        parser.error("N must be at least 1")
    if not 1 <= args.mss <= MAX_MSS:
        parser.error(f"MSS must be between 1 and {MAX_MSS} bytes")
    if not math.isfinite(args.timeout) or args.timeout <= 0:
        parser.error("timeout must be finite and greater than zero")

    try:
        with open(args.file_name, "rb") as source:
            if os.fstat(source.fileno()).st_size > MAX_SEQUENCE_NUMBER * args.mss:
                parser.error("the file is too large for the sequence numbers at this MSS")

            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as udp_socket:
                udp_socket.connect((args.server_host, args.port))
                start = time.monotonic()
                rdt_send(udp_socket, source, args.window_size, args.mss, args.timeout)
                elapsed = time.monotonic() - start
    except OSError as error:
        parser.exit(1, f"Client error: {error}\n")

    print(f"Transfer time = {elapsed:.6f} seconds")


if __name__ == "__main__":
    main()
