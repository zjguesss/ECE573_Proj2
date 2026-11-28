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
     - Checksum: The checksum of the payload. 16 but one's complement checksum
     as an integer.
    """
    # MOddular check for Even and Odds
    if len(payload) % 2:
        payload += b"\x00"
    # Read 2 bytes at a time and generate a tuple out of each pair.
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
     - Sequence: An unsigned 32-bit number assigned to this segment
     - Payload: The payload of the message meant to go out.

    Output:
     - Packet: The returned value is the entirety of the packed up payload
     into an 8 byte header.

    """
    #Take in three integers and produce the 8 header bytes.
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
    # Return early if the datagram is not exactly one header long.
    if len(packet) != HEADER.size:
        return None

    # Setting Tuples from unpacking the header.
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
     - UDP_Socket: A UDP socket with the server address set
     - Source: An open binary input file
     - Window_Size: Max number of outstanding segments
     - MSS: Maximum payload bytes per segment
     - Timeout: Retransmission interval in seconds.

    Output:
        None
    """
    base = 0 # The oldest unacknowledged sequence number
    next_sequence = 0 # The number to assign to the nextr new packet
    outstanding = {} # A Dictionary from sequence number to the payload
    #used for retransmission
    eof_sent = False # Has the empty end of file segment been sent yet?
    deadline = 0.0 # Time at which the current retransmission timer expires.

    # Continues if the EOF still needs to be sent or if we have unacknowledged packets.
    while not eof_sent or outstanding:
        #This while loop sends new packets as long as the EOF hasn't been sent.
        while not eof_sent and len(outstanding) < window_size:
            payload = source.read(mss)
            packet = data_packet(next_sequence, payload)
            udp_socket.send(packet)
            if not outstanding:
                deadline = time.monotonic() + timeout
            outstanding[next_sequence] = packet
            next_sequence += 1
            eof_sent = not payload

        # Converts the deadline into seconds left to wait before retransmission
        # Essentially just looking for the ack to ensure we didn't retransmit unless
        # necessary.
        remaining = deadline - time.monotonic()
        if remaining > 0 and select.select([udp_socket], [], [], remaining)[0]:
            sequence = ack_sequence(udp_socket.recv(MAX_DATAGRAM_SIZE))
            # Here we actually accept the ACK numbers for packets that are outstanding.
            if sequence is not None and base <= sequence < next_sequence:
                for acknowledged in range(base, sequence + 1):
                    del outstanding[acknowledged]
                base = sequence + 1
                deadline = time.monotonic() + timeout
            continue

        # Retransmit on timeout of the message.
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
    Command line entries from the user including the...
     - Server Address
     - Port
     - Input Filename
     - N
     - MSS
     and optionally --timeout.

    Output:
    Transfer time printed on a success.
    """
    # Parsing the arguments from the user over command line.
    parser = argparse.ArgumentParser(description="Send one file over UDP using Go-Back-N.")
    parser.add_argument("server_host", help="server hostname or IPv4 address")
    parser.add_argument("port", type=int, help="server UDP port (7735 for the project)")
    parser.add_argument("file_name", help="path to the input file")
    parser.add_argument("window_size", type=int, metavar="N")
    parser.add_argument("mss", type=int, metavar="MSS", help="payload bytes per segment")
    parser.add_argument("--timeout", type=float, default=0.25, metavar="SECONDS",
                        help="retransmission timeout in seconds (default: 0.25)")
    args = parser.parse_args()

    # Validate in the input values.
    if not 1 <= args.port <= 65535:
        parser.error("port must be between 1 and 65535")
    if args.window_size < 1:
        parser.error("N must be at least 1")
    if not 1 <= args.mss <= MAX_MSS:
        parser.error(f"MSS must be between 1 and {MAX_MSS} bytes")
    if not math.isfinite(args.timeout) or args.timeout <= 0:
        parser.error("timeout must be finite and greater than zero")

    try:
        # Open the file selected from the user, and read the raw inputted bytes.
        with open(args.file_name, "rb") as source:
            if os.fstat(source.fileno()).st_size > MAX_SEQUENCE_NUMBER * args.mss:
                parser.error("the file is too large for the sequence numbers at this MSS")

            # Set up the socket with UDP, then connect using send/recv.
            #No TCP handshaking is required.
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
