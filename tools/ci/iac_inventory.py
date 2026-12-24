"""The approved infrastructure of each environment, written from the decisions.

Every managed resource and every attribute that the configuration declares must be
listed here. Nothing in this file is generated from a plan, and no tool updates it:
a difference is either a defect or a change that needs review and approval.

Values come in four kinds:
- literals: fixed by the architecture;
- param(name): adjustable per deployment, checked here at its reference value;
- ref(address, attribute): determined by the provider, checked as a link to exactly
  that resource through a simulated value that is unique to it;
- Delegated(test): checked by the named assertion of the OpenTofu tests.
"""

import re

ACCOUNT = "000000000000"
REGION = "sa-east-1"
ENVIRONMENTS = ("production", "staging")
COSMETIC = {"description"}
POLICIES = {"policy", "assume_role_policy"}
ANYWHERE = "0.0.0.0/0"

# Host data protocol v1, individually reviewed source identities (RV2-01).
BOOT_FILES = {
    "modules/host/mount-data.sh.tftpl": "728e96ac4190e856a34f80f6c1f81619aacb66e5294ba0ba877539f854c0b076",
    "modules/host/init-data.sh.tftpl": "7a01ceae2503f0386753133c0ab86ec72417638ff636305deb5ffdf06c3ebee7",
    "modules/host/adopt-data.sh.tftpl": "79885e54879cf684a93d129fd1fab074b18c2b3c1c2ca6eb450b3984e803a2d4",
    "modules/host/data_volume.py": "97802c72f671fad4f0415c770c667c58e486b04a86c9f98f781455776d8d5faa",
    "modules/host/init_data.py": "7d46a83afbcc925f3f0cd8fa3aa852a50131f94000315f73807f749a4b063966",
    "modules/host/clarus-data.service": "53e9756b86e1a7a1bc6dfe00034842e05736b1f396ed0b56c4ab39dcaca6151a",
}


class Delegated(str):
    """An attribute whose exact content is asserted by an OpenTofu test."""


def inputs(environment):
    """Synthetic root inputs. Everything else uses the defaults of the root."""
    production = environment == "production"
    return {
        "account_id": ACCOUNT,
        "ami_id": "ami-00000000000000000",
        "bucket_suffix": "fixture",
        "docker_package_version": "99.0.0-fixture",
        "compose_package_version": "99.0.0-fixture",
        "domain": f"{'' if production else 'staging.'}clarus.example.invalid",
        "zone_id": "Z000000000000000",
    }


def simulated(address, attribute):
    short = re.sub(r"module\.(stack\.)?", "", address)
    slug = re.sub(r"[^a-z0-9]+", "-", short.lower()).strip("-")
    if attribute == "arn":
        return f"arn:aws:sim:{REGION}:{ACCOUNT}:{slug}"
    if attribute == "public_ip":
        return "192.0.2.10"
    return f"sim-{attribute}-{slug}"


class Inventory:
    def __init__(self, environment):
        if environment not in ENVIRONMENTS:
            raise ValueError(environment)
        self.environment = environment
        self.production = environment == "production"
        self.name = f"clarus-{environment}"
        self.resources = {}
        self.links = {}
        self.parameters = {}
        self._network()
        self._storage()
        self._database()
        self._host()
        self._stack()
        # Blocks that exist in the source and must have no instance here.
        other = "staging" if self.production else "production"
        self.dormant = {
            "module.stack.module.network.aws_vpc_security_group_egress_rule.smtp",
            f"module.stack.module.storage.aws_s3_bucket.{other}",
            f"module.stack.module.host.aws_ebs_volume.{other}",
        }
        self.data = {
            "module.stack.module.host.data.aws_ami.selected": {
                "filter": [
                    {
                        "name": "image-id",
                        "values": {"references": ["var.ami_id"]},
                    },
                    {"name": "architecture", "values": ["x86_64"]},
                    {
                        "name": "name",
                        "values": [
                            "ubuntu/images/hvm-ssd*/ubuntu-noble-24.04-amd64-server-*"
                        ],
                    },
                ],
                "owners": ["099720109477"],
            }
        }

    def add(self, module, resource, **attributes):
        prefix = f"module.stack.module.{module}." if module else "module.stack."
        address = prefix + resource
        if address in self.resources:
            raise ValueError(f"repeated inventory entry: {address}")
        self.resources[address] = attributes

    def ref(self, module, resource, attribute="id"):
        prefix = f"module.stack.module.{module}." if module else "module.stack."
        address = prefix + resource
        value = simulated(address, attribute)
        self.links.setdefault(address, {})[attribute] = value
        return value

    def param(self, name, value):
        self.parameters[name] = value
        return value

    def _network(self):
        block = "10.40" if self.production else "10.41"
        zones = self.param("availability_zones", [f"{REGION}a", f"{REGION}b"])
        vpc = self.ref("network", "aws_vpc.this")
        host = self.ref("network", "aws_security_group.host")
        database = self.ref("network", "aws_security_group.database")
        public = self.ref("network", "aws_route_table.public")
        private = self.ref("network", "aws_route_table.private")

        def add(resource, **attributes):
            self.add("network", resource, **attributes)

        def tag(suffix=""):
            return {"Name": self.name + suffix}

        add(
            "aws_vpc.this",
            cidr_block=f"{block}.0.0/16",
            enable_dns_support=True,
            enable_dns_hostnames=True,
            tags=tag(),
        )
        # No declared rule: OpenTofu then removes every rule of this group.
        add(
            "aws_default_security_group.closed", vpc_id=vpc, tags=tag("-default-closed")
        )
        add(
            "aws_subnet.host",
            vpc_id=vpc,
            cidr_block=f"{block}.0.0/20",
            availability_zone=zones[0],
            map_public_ip_on_launch=False,
            tags=tag("-host"),
        )
        for index, third in enumerate((16, 32)):
            add(
                f"aws_subnet.database[{index}]",
                vpc_id=vpc,
                cidr_block=f"{block}.{third}.0/20",
                availability_zone=zones[index],
                map_public_ip_on_launch=False,
                tags=tag(f"-db-{index + 1}"),
            )
            add(
                f"aws_route_table_association.database[{index}]",
                subnet_id=self.ref("network", f"aws_subnet.database[{index}]"),
                route_table_id=private,
            )
        add("aws_internet_gateway.this", vpc_id=vpc, tags=tag())
        add("aws_route_table.public", vpc_id=vpc, tags=tag("-public"))
        add("aws_route_table.private", vpc_id=vpc, tags=tag("-private"))
        add(
            "aws_route.internet",
            route_table_id=public,
            destination_cidr_block=ANYWHERE,
            gateway_id=self.ref("network", "aws_internet_gateway.this"),
        )
        add(
            "aws_route_table_association.host",
            subnet_id=self.ref("network", "aws_subnet.host"),
            route_table_id=public,
        )
        add(
            "aws_vpc_endpoint.s3",
            vpc_id=vpc,
            service_name=f"com.amazonaws.{REGION}.s3",
            vpc_endpoint_type="Gateway",
            route_table_ids=[public],
            tags=tag("-s3"),
        )
        add("aws_security_group.host", name=f"{self.name}-host", vpc_id=vpc)
        add("aws_security_group.database", name=f"{self.name}-db", vpc_id=vpc)

        def rule(direction, name, group, port, **peer):
            add(
                f"aws_vpc_security_group_{direction}_rule.{name}",
                security_group_id=group,
                ip_protocol="tcp",
                from_port=port,
                to_port=port,
                **peer,
            )

        rule("ingress", 'web["80"]', host, 80, cidr_ipv4=ANYWHERE)
        rule("ingress", 'web["443"]', host, 443, cidr_ipv4=ANYWHERE)
        rule("ingress", "postgres", database, 5432, referenced_security_group_id=host)
        rule("egress", "postgres", host, 5432, referenced_security_group_id=database)
        rule("egress", "https", host, 443, cidr_ipv4=ANYWHERE)  # D-F3B-R02

    def _storage(self):
        prefix = f"{self.name}-{inputs(self.environment)['bucket_suffix']}"
        names = {kind: f"{prefix}-{kind}" for kind in ("documents", "recovery")}
        arns = {kind: f"arn:aws:s3:::{name}" for kind, name in names.items()}
        self.document_arn = arns["documents"]

        def add(resource, **attributes):
            self.add("storage", resource, **attributes)

        for kind, name in names.items():
            bucket = self.ref("storage", f'aws_s3_bucket.{self.environment}["{kind}"]')
            add(
                f'aws_s3_bucket.{self.environment}["{kind}"]',
                bucket=name,
                force_destroy=not self.production,
            )
            add(
                f'aws_s3_bucket_public_access_block.private["{kind}"]',
                bucket=bucket,
                block_public_acls=True,
                block_public_policy=True,
                ignore_public_acls=True,
                restrict_public_buckets=True,
            )
            add(
                f'aws_s3_bucket_ownership_controls.private["{kind}"]',
                bucket=bucket,
                rule=[{"object_ownership": "BucketOwnerEnforced"}],
            )
            add(  # D-F3B-R04
                f'aws_s3_bucket_server_side_encryption_configuration.private["{kind}"]',
                bucket=bucket,
                rule=[
                    {
                        "apply_server_side_encryption_by_default": [
                            {"sse_algorithm": "AES256"}
                        ]
                    }
                ],
            )
            add(
                f"aws_s3_bucket_versioning.{kind}",
                bucket=bucket,
                versioning_configuration=[{"status": "Disabled"}],
            )
            statements = [
                {
                    "Effect": "Deny",
                    "Principal": "*",
                    "Action": "s3:*",
                    "Resource": [arns[kind], f"{arns[kind]}/*"],
                    "Condition": {"Bool": {"aws:SecureTransport": "false"}},
                }
            ]
            if kind == "recovery":
                statements.append(
                    {
                        "Effect": "Deny",
                        "Principal": "*",
                        "Action": "s3:*",
                        "Resource": [arns[kind], f"{arns[kind]}/*"],
                        "Condition": {
                            "ArnEquals": {
                                "aws:PrincipalArn": self.role_arn(f"{self.name}-host")
                            }
                        },
                    }
                )
            add(
                f'aws_s3_bucket_policy.tls["{kind}"]',
                bucket=bucket,
                policy=policy(*statements),
            )
            cleanup = {
                "status": "Enabled",
                "abort_incomplete_multipart_upload": [{"days_after_initiation": 7}],
            }
            if kind == "documents":
                lifecycle = {"id": "abort-incomplete-uploads", **cleanup}
            else:
                days = self.param("recovery_retention_days", 30)
                lifecycle = {
                    "id": "expire-recovery-copies",
                    "expiration": [{"days": days}],
                    **cleanup,
                }
            add(
                f"aws_s3_bucket_lifecycle_configuration.{kind}",
                bucket=bucket,
                rule=[lifecycle],
            )
        add(
            "aws_iam_role.backup",
            name=f"{self.name}-backup",
            assume_role_policy=policy(
                {
                    "Effect": "Allow",
                    "Action": "sts:AssumeRole",
                    "Principal": {"AWS": f"arn:aws:iam::{ACCOUNT}:root"},
                    "Condition": {
                        "ArnEquals": {
                            "aws:PrincipalArn": self.role_arn(
                                f"{self.name}-backup-executor"
                            )
                        }
                    },
                }
            ),
        )
        add(
            "aws_iam_role_policy.backup",
            name="document-recovery",
            role=f"{self.name}-backup",
            policy=policy(
                allow("s3:ListBucket", arns["documents"]),
                allow("s3:GetObject", f"{arns['documents']}/d/s3/*"),
                allow("s3:PutObject", f"{arns['recovery']}/*"),
            ),
        )

    def _database(self):
        def add(resource, **attributes):
            self.add("database", resource, **attributes)

        add(
            "aws_db_subnet_group.this",
            name=self.name,
            subnet_ids=[
                self.ref("network", f"aws_subnet.database[{index}]") for index in (0, 1)
            ],
        )
        add(
            "aws_db_parameter_group.this",
            name=f"{self.name}-postgres18",
            family="postgres18",
            parameter=[
                {
                    "name": "rds.force_ssl",
                    "value": "1",
                    "apply_method": "pending-reboot",
                }
            ],
        )
        for log in ("postgresql", "upgrade"):
            add(
                f'aws_cloudwatch_log_group.database["{log}"]',
                name=f"/aws/rds/instance/{self.name}/{log}",
                retention_in_days=30,
            )
        backup_hour = self.param("database_backup_hour_utc", 4)
        maintenance_hour = self.param("database_maintenance_hour_utc", 6)
        attributes = dict(
            identifier=self.name,
            engine="postgres",
            engine_version=self.param("engine_version", "18.7"),
            instance_class=self.param("db_instance_class", "db.t4g.small"),
            db_name="clarus_local",
            username="clarus_admin",
            manage_master_user_password=True,
            port=5432,
            db_subnet_group_name=self.name,
            vpc_security_group_ids=[self.ref("network", "aws_security_group.database")],
            parameter_group_name=f"{self.name}-postgres18",
            publicly_accessible=False,
            multi_az=False,
            storage_type="gp3",
            storage_encrypted=True,
            allocated_storage=self.param("db_allocated_storage", 20),
            max_allocated_storage=self.param("db_max_allocated_storage", 100),
            auto_minor_version_upgrade=False,
            allow_major_version_upgrade=False,
            apply_immediately=False,
            backup_retention_period=self.param(
                "database_backup_days", 7 if self.production else 1
            ),
            backup_window=f"{backup_hour:02d}:00-{backup_hour:02d}:30",
            maintenance_window=f"sun:{maintenance_hour:02d}:00-sun:{maintenance_hour + 1:02d}:00",
            deletion_protection=self.production,
            skip_final_snapshot=not self.production,
            final_snapshot_identifier=(
                f"{self.name}-final" if self.production else None
            ),
            delete_automated_backups=not self.production,
            copy_tags_to_snapshot=True,
            enabled_cloudwatch_logs_exports=["postgresql", "upgrade"],
        )
        add("aws_db_instance.this", **attributes)

    def _host(self):
        volume = f"aws_ebs_volume.{self.environment}[0]"
        volume_id = self.ref("host", volume)
        snapshot_tag = {"ClarusSnapshot": self.name}
        logs = f"arn:aws:logs:{REGION}:{ACCOUNT}:log-group:/clarus/{self.environment}/*"
        snapshots = f"arn:aws:ec2:{REGION}::snapshot/*"

        def add(resource, **attributes):
            self.add("host", resource, **attributes)

        add(
            volume,
            availability_zone=self.parameters["availability_zones"][0],
            size=self.param("data_volume_gib", 30),
            type="gp3",
            encrypted=True,
            tags={"Name": f"{self.name}-data", **snapshot_tag},
        )
        add(
            "aws_instance.this",
            ami=self.param("ami_id", inputs(self.environment)["ami_id"]),
            instance_type=self.param("instance_type", "t3a.medium"),
            subnet_id=self.ref("network", "aws_subnet.host"),
            vpc_security_group_ids=[self.ref("network", "aws_security_group.host")],
            associate_public_ip_address=True,
            iam_instance_profile=f"{self.name}-host",
            monitoring=self.param("detailed_monitoring", True),
            user_data=Delegated("HOST_BOOTSTRAP"),
            user_data_replace_on_change=True,
            metadata_options=[
                {
                    "http_endpoint": "enabled",
                    "http_tokens": "required",
                    "http_put_response_hop_limit": 2,
                    "http_protocol_ipv6": "disabled",
                    "instance_metadata_tags": "disabled",
                }
            ],
            root_block_device=[
                {
                    "encrypted": True,
                    "volume_type": "gp3",
                    "volume_size": self.param("root_volume_gib", 30),
                    "delete_on_termination": True,
                }
            ],
            tags={"Name": self.name},
        )
        instance = self.ref("host", "aws_instance.this")
        add(
            "aws_volume_attachment.data",
            device_name="/dev/sdf",
            volume_id=volume_id,
            instance_id=instance,
            stop_instance_before_detaching=True,
        )
        add("aws_eip.this", domain="vpc", instance=instance, tags={"Name": self.name})
        add(
            "aws_iam_instance_profile.this",
            name=f"{self.name}-host",
            role=f"{self.name}-host",
        )
        for role, service in (("host", "ec2"), ("snapshots", "dlm")):
            add(
                f"aws_iam_role.{role}",
                name=f"{self.name}-{role}",
                assume_role_policy=policy(
                    {
                        "Effect": "Allow",
                        "Action": "sts:AssumeRole",
                        "Principal": {"Service": f"{service}.amazonaws.com"},
                    }
                ),
            )
        add(
            "aws_iam_role_policy.host",
            name="runtime-session-and-logs",
            role=f"{self.name}-host",
            policy=policy(
                allow("s3:ListBucket", self.document_arn),
                allow(
                    ["s3:GetObject", "s3:PutObject", "s3:DeleteObject"],
                    f"{self.document_arn}/d/s3/*",
                ),
                allow("ssm:UpdateInstanceInformation", "*"),
                allow(
                    [
                        "ssmmessages:CreateControlChannel",
                        "ssmmessages:CreateDataChannel",
                        "ssmmessages:OpenControlChannel",
                        "ssmmessages:OpenDataChannel",
                    ],
                    "*",
                ),
                allow(
                    [
                        "ssm:GetParameter",
                        "ssm:GetParameters",
                        "ssm:GetParametersByPath",
                    ],
                    f"arn:aws:ssm:{REGION}:{ACCOUNT}:parameter"
                    f"/clarus/{self.environment}/runtime/*",
                ),
                allow(
                    ["logs:CreateLogStream", "logs:PutLogEvents"],
                    f"{logs}:log-stream:*",
                ),
                allow("logs:DescribeLogStreams", f"{logs}:*"),
                allow(
                    "cloudwatch:PutMetricData",
                    "*",
                    {"cloudwatch:namespace": f"Clarus/{self.environment}"},
                ),
            ),
        )
        add(
            "aws_iam_role_policy.snapshots",
            name="data-volume-snapshot",
            role=f"{self.name}-snapshots",
            policy=policy(
                allow(
                    [
                        "ec2:DescribeVolumes",
                        "ec2:DescribeSnapshots",
                        "ec2:DescribeInstances",
                        "ec2:DescribeTags",
                        "ec2:DescribeAvailabilityZones",
                    ],
                    "*",
                ),
                allow(
                    "ec2:CreateSnapshot",
                    [f"arn:aws:ec2:{REGION}:{ACCOUNT}:volume/{volume_id}", snapshots],
                ),
                allow(
                    "ec2:CreateTags", snapshots, {"ec2:CreateAction": "CreateSnapshot"}
                ),
                allow(
                    ["ec2:DeleteSnapshot", "ec2:CreateTags"],
                    snapshots,
                    {"ec2:ResourceTag/ClarusSnapshot": self.name},
                ),
            ),
        )
        add(
            "aws_dlm_lifecycle_policy.data",
            execution_role_arn=self.ref("host", "aws_iam_role.snapshots", "arn"),
            state="ENABLED",
            policy_details=[
                {
                    "resource_types": ["VOLUME"],
                    "target_tags": snapshot_tag,
                    "schedule": [
                        {
                            "name": "daily",
                            "copy_tags": True,
                            "create_rule": [
                                {
                                    "interval": 24,
                                    "interval_unit": "HOURS",
                                    "times": [
                                        f"{self.param('snapshot_hour_utc', 5):02d}:00"
                                    ],
                                }
                            ],
                            "retain_rule": [
                                {
                                    "interval": 30
                                    if self.production
                                    else self.param(
                                        "staging_snapshot_retention_days", 7
                                    ),
                                    "interval_unit": "DAYS",
                                }
                            ],
                            "tags_to_add": snapshot_tag,
                        }
                    ],
                }
            ],
        )

    def _stack(self):
        values = inputs(self.environment)
        topic = self.ref("", "aws_sns_topic.alarms", "arn")
        instance = {"InstanceId": self.ref("host", "aws_instance.this")}
        database = {"DBInstanceIdentifier": self.name}
        self.add(
            "",
            "aws_route53_record.host",
            zone_id=self.param("zone_id", values["zone_id"]),
            name=self.param("domain", values["domain"]),
            type="A",
            ttl=300,
            records=[self.ref("host", "aws_eip.this", "public_ip")],
        )
        for log in ("application", "worker", "ingress", "session"):
            self.add(
                "",
                f'aws_cloudwatch_log_group.host["{log}"]',
                name=f"/clarus/{self.environment}/{log}",
                retention_in_days=30,
            )
        self.add(
            "",
            "aws_sns_topic.alarms",
            name=f"{self.name}-alarms",
            kms_master_key_id=self.ref("", "aws_kms_key.alarms", "arn"),
        )
        self.add(
            "",
            "aws_kms_key.alarms",
            enable_key_rotation=True,
            deletion_window_in_days=30,
            policy=policy(
                {
                    "Effect": "Allow",
                    "Principal": {"AWS": f"arn:aws:iam::{ACCOUNT}:root"},
                    "Action": "kms:*",
                    "Resource": "*",
                },
                {
                    "Effect": "Allow",
                    "Principal": {"Service": "cloudwatch.amazonaws.com"},
                    "Action": ["kms:Decrypt", "kms:GenerateDataKey*"],
                    "Resource": "*",
                    "Condition": {"StringEquals": {"aws:SourceAccount": ACCOUNT}},
                },
            ),
        )
        below, above = "LessThanThreshold", "GreaterThanThreshold"
        at_least = "GreaterThanOrEqualToThreshold"
        connections = self.param("database_connections_alarm", 80)
        for name, namespace, metric, comparison, threshold, dimensions, statistic in (
            ("host-status", "EC2", "StatusCheckFailed", at_least, 1, instance, "Maximum"),
            ("host-credits", "EC2", "CPUCreditBalance", below, 10, instance, "Average"),
            ("db-storage", "RDS", "FreeStorageSpace", below, 5 * 2**30, database, "Minimum"),
            ("db-cpu", "RDS", "CPUUtilization", above, 80, database, "Average"),
            ("db-connections", "RDS", "DatabaseConnections", above, connections, database, "Maximum"),
        ):  # fmt: skip
            self.add(
                "",
                f'aws_cloudwatch_metric_alarm.reference["{name}"]',
                alarm_name=f"{self.name}-{name}",
                namespace=f"AWS/{namespace}",
                metric_name=metric,
                comparison_operator=comparison,
                threshold=threshold,
                dimensions=dimensions,
                statistic=statistic,
                period=300,
                evaluation_periods=2,
                treat_missing_data="missing",
                alarm_actions=[topic],
                ok_actions=[topic],
            )

    @staticmethod
    def role_arn(name):
        return f"arn:aws:iam::{ACCOUNT}:role/{name}"


def policy(*statements):
    return {"Version": "2012-10-17", "Statement": list(statements)}


def allow(action, resource, equals=None):
    statement = {"Effect": "Allow", "Action": action, "Resource": resource}
    if equals:
        statement["Condition"] = {"StringEquals": equals}
    return statement


# The only provider, bound to the account that the operator names.
PROVIDERS = {
    "aws": {
        "allowed_account_ids": {"references": ["var.account_id"]},
        "default_tags": [
            {
                "tags": {
                    "references": ["local.environment"],
                }
            }
        ],
        "region": {"references": ["var.region"]},
    }
}
