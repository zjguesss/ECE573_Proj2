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

    total = sum(word for (word,) in struct.iter_unpack("!H", payload))
    while total >> 16:
        total = (total & 0xFFFF) + (total >> 16)
    return (~total) & 0xFFFF


def ack_packet(sequence):
    """
    Purpose:
    Builds the ACK for an accepted segment

    Input:
     - Sequence: The number being ack'd

     output:
     - An 8 byte ACK header as bytes
    """
    return HEADER.pack(sequence, 0, ACK_TYPE)


def rdt_receive(udp_socket, output, loss_probability):
    """
    Purpose:
    Simulate packet loss and accept valid data in sequence until
    the end of the file.

    Input:
     - UDP_Socket: A bound UDP Socket
     - Output: An open binary output file
     - Loss_Probability: The chance of a simulated drop

    Output:
     - A tuple containing the sender address and EOF sequence number
    """
    expected_sequence = 0
    sender = None

    while True:
        # Returns the packet/address as a tuple.
        packet, address = udp_socket.recvfrom(MAX_DATAGRAM_SIZE)
        if len(packet) < HEADER.size or (sender is not None and address != sender):
            continue

        # Read the first 8 byte of the datagram (the header)
        sequence, checksum, packet_type = HEADER.unpack_from(packet)
        if packet_type != DATA_TYPE:
            continue

        # Simulating the packet loss here
        if random.random() <= loss_probability:
            print(f"Packet loss, sequence number = {sequence}", flush=True)
            continue

        # We discard the packet if the checksum doesn't match or this is not
        # the expected sequence.
        payload = packet[HEADER.size:]
        if sequence != expected_sequence or checksum != payload_checksum(payload):
            continue

        # Handle the file Data or End of file here.
        if not payload:
            return address, sequence

        sender = address
        output.write(payload)
        udp_socket.sendto(ack_packet(sequence), sender)
        expected_sequence += 1


def main():
    """
    Purpose:
    Bind the UDP socket, then receive and save one file, then send the final ACK.
    
    Input: Command line inputs, containing...
     - Port: IDP Listen port 
     - File_Name: Pass to the outputfile
     - P: Loss Probability
    
    Output:
     - Prints out the listening and saved messages into the command line. 
    """
    # Parse arguments from the user.
    parser = argparse.ArgumentParser(description="Receive one file and simulate UDP packet loss.")
    parser.add_argument("port", type=int, help="UDP listen port (7735 for the project)")
    parser.add_argument("file_name", type=Path, help="path to the output file")
    parser.add_argument("p", type=float, help="packet loss probability, between 0 and 1")
    args = parser.parse_args()
    # Error checking the object
    if not 1 <= args.port <= 65535:
        parser.error("port must be between 1 and 65535")
    if not 0 < args.p < 1:
        parser.error("p must be greater than 0 and less than 1")

    output_path = args.file_name
    try:
        #Bind the UDP Socket and listen on the specified port on all IP interfaces.
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as udp_socket:
            udp_socket.bind(("", args.port))
            #We have a temporary fille here
            with tempfile.TemporaryDirectory(dir=output_path.parent) as temp_dir:
                partial_path = Path(temp_dir) / "transfer"
                with partial_path.open("wb") as output:
                    print(f"Listening on UDP port {args.port}", flush=True)
                    sender, eof_sequence = rdt_receive(udp_socket, output, args.p)
                #Save the completed file and replaces the existing file at that destination.
                partial_path.replace(output_path)
                udp_socket.sendto(ack_packet(eof_sequence), sender)
    #Handles Keyboard interrupts and errors.
    except OSError as error:
        parser.exit(1, f"Server error: {error}\n")
    except KeyboardInterrupt:
        parser.exit(130, "Transfer interrupted\n")

    print(f"Saved {output_path}")


if __name__ == "__main__":
    main()
