// SPDX-License-Identifier: MIT
/* Exercise two initially down CAN interfaces on the same isolated test bus. */
#include <errno.h>
#include <linux/can.h>
#include <linux/can/netlink.h>
#include <linux/can/raw.h>
#include <linux/rtnetlink.h>
#include <net/if.h>
#include <poll.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <unistd.h>

struct request {
	struct nlmsghdr hdr;
	struct ifinfomsg link;
	unsigned char attrs[256];
};

static struct rtattr *attr(struct request *req, int type, const void *data, size_t len)
{
	size_t off = NLMSG_ALIGN(req->hdr.nlmsg_len);
	struct rtattr *r = (void *)((char *)req + off);

	if (off + RTA_SPACE(len) > sizeof(*req))
		abort();
	r->rta_type = type;
	r->rta_len = RTA_LENGTH(len);
	if (len)
		memcpy(RTA_DATA(r), data, len);
	req->hdr.nlmsg_len = off + RTA_SPACE(len);
	return r;
}

static int link_change(int fd, unsigned int index, unsigned int rate, int up)
{
	static unsigned int seq;
	struct sockaddr_nl kernel = { .nl_family = AF_NETLINK };
	struct request req = {
		.hdr = {
			.nlmsg_len = NLMSG_LENGTH(sizeof(req.link)),
			.nlmsg_type = RTM_NEWLINK,
			.nlmsg_flags = NLM_F_REQUEST | NLM_F_ACK,
			.nlmsg_seq = ++seq,
		},
		.link = {
			.ifi_family = AF_UNSPEC,
			.ifi_index = index,
			.ifi_change = rate ? 0 : IFF_UP,
			.ifi_flags = up ? IFF_UP : 0,
		},
	};
	struct {
		struct nlmsghdr hdr;
		struct nlmsgerr err;
		unsigned char data[512];
	} ack;
	ssize_t len;

	if (rate) {
		struct can_bittiming timing = { .bitrate = rate };
		struct rtattr *info, *data;

		info = attr(&req, IFLA_LINKINFO | NLA_F_NESTED, NULL, 0);
		attr(&req, IFLA_INFO_KIND, "can", sizeof("can"));
		data = attr(&req, IFLA_INFO_DATA | NLA_F_NESTED, NULL, 0);
		attr(&req, IFLA_CAN_BITTIMING, &timing, sizeof(timing));
		data->rta_len = (char *)&req + req.hdr.nlmsg_len - (char *)data;
		info->rta_len = (char *)&req + req.hdr.nlmsg_len - (char *)info;
	}
	if (sendto(fd, &req, req.hdr.nlmsg_len, 0, (void *)&kernel, sizeof(kernel)) < 0)
		return -1;
	len = recv(fd, &ack, sizeof(ack), 0);
	if (len < 0)
		return -1;
	if (len < (ssize_t)NLMSG_LENGTH(sizeof(ack.err)) ||
	    ack.hdr.nlmsg_type != NLMSG_ERROR || ack.hdr.nlmsg_seq != seq) {
		errno = EPROTO;
		return -1;
	}
	if (ack.err.error) {
		errno = -ack.err.error;
		return -1;
	}
	return 0;
}

static int can_socket(unsigned int index)
{
	struct sockaddr_can addr = { .can_family = AF_CAN, .can_ifindex = index };
	int fd = socket(PF_CAN, SOCK_RAW, CAN_RAW);
	int off = 0;

	if (fd < 0)
		return -1;
	if (setsockopt(fd, SOL_CAN_RAW, CAN_RAW_LOOPBACK, &off, sizeof(off)) ||
	    bind(fd, (void *)&addr, sizeof(addr))) {
		close(fd);
		return -1;
	}
	return fd;
}

static int exchange(int tx, int rx, canid_t id, uint8_t n)
{
	struct can_frame out = { .can_id = id, .can_dlc = n }, in;
	struct pollfd pfd = { .fd = rx, .events = POLLIN };
	int ret;

	for (int i = 0; i < n; i++)
		out.data[i] = (uint8_t)(id + 17 * i + n);
	if (write(tx, &out, sizeof(out)) != sizeof(out))
		return -1;
	ret = poll(&pfd, 1, 2000);
	if (!ret)
		errno = ETIMEDOUT;
	if (ret <= 0)
		return -1;
	if (!(pfd.revents & POLLIN)) {
		errno = EIO;
		return -1;
	}
	if (read(rx, &in, sizeof(in)) != sizeof(in) || in.can_id != id ||
	    in.can_dlc != n || (!(id & CAN_RTR_FLAG) && memcmp(in.data, out.data, n))) {
		errno = EBADMSG;
		return -1;
	}
	return 0;
}

int main(int argc, char **argv)
{
	unsigned int index[2];
	int fd[2] = { -1, -1 }, active = 0, ret = 1;
	int nl;

	if (argc != 1 && argc != 3) {
		fprintf(stderr, "Usage: %s [can0 can1]\n", argv[0]);
		return 2;
	}
	index[0] = if_nametoindex(argc == 3 ? argv[1] : "can0");
	index[1] = if_nametoindex(argc == 3 ? argv[2] : "can1");
	if (!index[0] || !index[1] || index[0] == index[1]) {
		fprintf(stderr, "Two distinct CAN interfaces are required\n");
		return 2;
	}
	nl = socket(AF_NETLINK, SOCK_RAW, NETLINK_ROUTE);
	if (nl < 0) {
		perror("NETLINK_ROUTE");
		return 1;
	}
	for (int i = 0; i < 2; i++) {
		if (link_change(nl, index[i], 500000, 0) || link_change(nl, index[i], 0, 1)) {
			perror("CAN bitrate/up");
			goto done;
		}
		active++;
		fd[i] = can_socket(index[i]);
		if (fd[i] < 0) {
			perror("CAN_RAW");
			goto done;
		}
	}
	for (int i = 0; i < 2; i++) {
		int a = fd[i], b = fd[1 - i];

		if (exchange(a, b, 0x213 + i, 8) ||
		    exchange(a, b, CAN_EFF_FLAG | (0x1abcde0 + i), 5) ||
		    exchange(a, b, CAN_RTR_FLAG | (0x321 + i), 4) ||
		    exchange(a, b, 0x720 + i, 0)) {
			perror("CAN frame exchange");
			goto done;
		}
	}
	ret = 0;
done:
	while (active > 0) {
		active--;
		if (fd[active] >= 0)
			close(fd[active]);
		if (link_change(nl, index[active], 0, 0)) {
			perror("CAN down");
			ret = 1;
		}
	}
	close(nl);
	if (!ret)
		puts("D213 CAN PASS: 500000 bit/s, 8 frames, SFF EFF RTR DLC0 bidirectional");
	return ret;
}
