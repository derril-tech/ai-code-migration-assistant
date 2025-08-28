import { Entity, Column, PrimaryGeneratedColumn, CreateDateColumn, ManyToOne, JoinColumn, OneToMany } from 'typeorm';
import { Project } from './project.entity';
import { Module } from './module.entity';
import { DepEdge } from './dep-edge.entity';
import { RiskFlag } from './risk-flag.entity';
import { Patch } from './patch.entity';
import { Build } from './build.entity';

@Entity('snapshots')
export class Snapshot {
    @PrimaryGeneratedColumn('uuid')
    id: string;

    @Column({ name: 'project_id', type: 'uuid' })
    projectId: string;

    @Column({ type: 'text' })
    commitSha: string;

    @Column({ type: 'text' })
    branch: string;

    @Column({ type: 'text', name: 's3_tar' })
    s3Tar: string;

    @CreateDateColumn({ name: 'created_at' })
    createdAt: Date;

    @ManyToOne(() => Project, project => project.snapshots)
    @JoinColumn({ name: 'project_id' })
    project: Project;

    @OneToMany(() => Module, module => module.snapshot)
    modules: Module[];

    @OneToMany(() => DepEdge, depEdge => depEdge.snapshot)
    depEdges: DepEdge[];

    @OneToMany(() => RiskFlag, riskFlag => riskFlag.snapshot)
    riskFlags: RiskFlag[];

    @OneToMany(() => Patch, patch => patch.snapshot)
    patches: Patch[];

    @OneToMany(() => Build, build => build.snapshot)
    builds: Build[];
}
