// SPDX-License-Identifier: GPL-2.0-only
/* QEMU-only external frame source, no real hardware counterpart. */
#include <linux/module.h>
#include <linux/platform_device.h>
#include <media/v4l2-async.h>
#include <media/v4l2-subdev.h>

struct test_source {
	struct v4l2_subdev sd;
	struct media_pad pad;
};

static int test_fmt(struct v4l2_subdev *sd, struct v4l2_subdev_state *state,
		    struct v4l2_subdev_format *fmt)
{
	fmt->format = (struct v4l2_mbus_framefmt) {
		.width = 720, .height = 480, .field = V4L2_FIELD_NONE,
		.code = MEDIA_BUS_FMT_YUYV8_2X8, .colorspace = V4L2_COLORSPACE_SMPTE170M,
	};
	return 0;
}

static int test_stream(struct v4l2_subdev *sd, int on)
{
	return 0;
}

static const struct v4l2_subdev_pad_ops pads = { .get_fmt = test_fmt };
static const struct v4l2_subdev_video_ops video = { .s_stream = test_stream };
static const struct v4l2_subdev_ops ops = { .pad = &pads, .video = &video };

static int test_probe(struct platform_device *pdev)
{
	struct test_source *s = devm_kzalloc(&pdev->dev, sizeof(*s), GFP_KERNEL);
	int ret;

	if (!s)
		return -ENOMEM;
	v4l2_subdev_init(&s->sd, &ops);
	s->sd.dev = &pdev->dev;
	s->sd.owner = THIS_MODULE;
	s->sd.entity.function = MEDIA_ENT_F_CAM_SENSOR;
	strscpy(s->sd.name, "QEMU parallel input");
	s->pad.flags = MEDIA_PAD_FL_SOURCE;
	platform_set_drvdata(pdev, s);
	ret = media_entity_pads_init(&s->sd.entity, 1, &s->pad);
	if (ret)
		return ret;
	ret = v4l2_async_register_subdev(&s->sd);
	if (ret)
		media_entity_cleanup(&s->sd.entity);
	return ret;
}

static void test_remove(struct platform_device *pdev)
{
	struct test_source *s = platform_get_drvdata(pdev);

	v4l2_async_unregister_subdev(&s->sd);
	media_entity_cleanup(&s->sd.entity);
}

static const struct of_device_id test_match[] = {
	{ .compatible = "qemu,digital-video-input" }, {}
};

static struct platform_driver test_driver = {
	.driver = { .name = "qemu-video-input", .of_match_table = test_match },
	.probe = test_probe, .remove = test_remove,
};
module_platform_driver(test_driver);
MODULE_LICENSE("GPL");
